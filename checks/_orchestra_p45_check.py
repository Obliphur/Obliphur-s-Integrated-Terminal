"""P45 第一轮整改综合离线检查：覆盖全部 30 项产品问题与 1 项环境风险（不调用真实外部模型）。"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra.runtime import Job, ModelFailed
from orchestra import (
    acceptance, artifacts, areas, board, capabilities, communications,
    decisions, edit_tools, experience, files_flow, loop_guard, metering,
    metrics, org_adjust, org_advisor, project_tools, scheduler,
    source_tools, tasks, toolsets, verifier, work_state, workspace,
)


def _make_desk(folder: Path, graph=None):
    import copy
    folder.mkdir(parents=True, exist_ok=True)
    if graph is None:
        graph = board.initial()
    data = copy.deepcopy(graph)
    board_path = folder / 'canvas' / 'board.json'
    if not board_path.exists():
        data['revision'] = 0
    board.update(folder, data)
    desk = Desk(folder)
    return desk


def _load_graph(desk: Desk):
    return board.load(desk.folder)


def _add_api_profile(g):
    if not any(p['id'] == 'p_api' for p in g['profiles']):
        g['profiles'].append(dict(id='p_api', name='CODEX', provider='codex', model='gpt-4o-mini', instruction=''))


def _basic_graph(tmp: Path, *, level=2, mount=True):
    ws = tmp / 'ws'
    ws.mkdir(parents=True, exist_ok=True)
    g = board.initial()
    g['rooms'][1].update(name='主管', profile='demo', delegate=True)
    g['rooms'][2].update(name='开发', profile='demo')
    g['edges'] = [['main', 'one'], ['main', 'two'], ['one', 'two']]
    g['relations'] = [
        dict(source='main', target='one', actions=['send', 'delegate', 'notice']),
        dict(source='main', target='two', actions=['send', 'delegate', 'notice']),
        dict(source='one', target='two', actions=['send', 'delegate', 'review', 'supervise']),
        dict(source='two', target='one', actions=['notice']),
    ]
    if mount:
        g['areas'] = [dict(id='a1', name='工作区', x=-300, y=0, w=600, h=300, folders=[str(ws)], level=level, color='jade')]
    return g, ws


# ----------------------------------------------------------------------
# 02: 取消与待确认/预算挂起竞态
# ----------------------------------------------------------------------
def _make_hub(folder: Path, graph=None):
    desk = _make_desk(folder, graph)
    hub = Hub(desk)
    return desk, hub


def check_02_cancel_race(tmp: Path):
    g, _ = _basic_graph(tmp / 'p02', mount=False)
    g['budget_tokens'] = 10
    g['budget_policy'] = 'pause'
    desk, hub = _make_hub(tmp / 'p02_hub', g)
    g = _load_graph(desk)

    # 2a: wait() 在 cancel 置位后绝不落盘为 待确认 / 预算挂起
    t = tasks.create(dict(source='main', target='one', message='测试取消竞态'), g, desk.catalog.stamp())
    desk.tasks.save(t)
    job = Job(desk, {}, g, tree=t)
    job.cancel.set()
    try:
        job.wait('待确认', '是否继续？')
        raise AssertionError('取消后 wait 不应成功')
    except ValueError as exc:
        assert '已取消' in str(exc)

    # 2b: 用量恰好达到 10/10 时取消，_charge 保留用量但不写入 budget_reply
    t2 = tasks.create(dict(source='main', target='one', message='预算10取消', budget_tokens=10, budget_policy='pause'),
                      g, desk.catalog.stamp())
    t2['run'] = 'run_p02'
    desk.tasks.save(t2)
    job2 = Job(desk, {}, g, tree=t2)
    job2.cancel.set()
    n2 = tasks.current(job2.t)
    ctx = dict(usage=dict(input_tokens=6, output_tokens=4, cached_tokens=0))
    job2._charge(n2, 'demo', 'hi', '{"reply":"旧回复"}', ctx, time.monotonic(), reply=['{"reply":"旧回复"}', 's1', 'ok'])
    assert job2.t['in_tokens'] + job2.t['out_tokens'] == 10
    assert 'budget_reply' not in n2

    # 2c: 批量取消时一名待确认、一名运行中，只取消运行中，且运行中节点刚刚进入等待状态时也不覆盖
    desk3, hub3 = _make_hub(tmp / 'p02_batch', g)
    tw = tasks.create(dict(source='main', target='one', message='待确认任务'), g, desk3.catalog.stamp())
    tw.update(status='待确认', question='请选择')
    tw['nodes'][0]['state'] = '待确认'
    desk3.tasks.save(tw)
    desk3.states[tw['id']] = tasks.public(tw)

    tr = tasks.create(dict(source='main', target='two', message='运行任务'), g, desk3.catalog.stamp())
    tr.update(status='执行中')
    tr['nodes'][0]['state'] = '执行中'
    desk3.tasks.save(tr)
    running_job = Job(desk3, {}, g, tree=tr)
    hub3.jobs[tr['id']] = running_job
    desk3.states[tr['id']] = tasks.public(tr)

    res = hub3.request(dict(op='cancel_active', canvas='default', confirmed=True,
                            versions={tw['id']: tw['rev'], tr['id']: tr['rev']}))
    assert res['count'] == 1
    assert running_job.cancel.is_set()
    # 模拟运行线程随后尝试切到待确认
    try:
        running_job.wait('待确认', '迟到的确认')
        raise AssertionError('已取消任务不能再变回待确认')
    except ValueError:
        pass
    assert desk3.tasks.load(tw['id'])['status'] == '待确认'

    # 2d: run() 中预算恰好 10/10 取消，最终必须是 已取消 且不含 budget_reply
    desk4, hub4 = _make_hub(tmp / 'p02_run', board.initial())
    g4 = _load_graph(desk4)
    g4['rooms'][1].update(name='主管', profile='demo', delegate=True)
    g4['rooms'][2].update(name='开发', profile='demo')
    g4['budget_tokens'] = 10
    g4['budget_policy'] = 'pause'
    g4 = board.update(desk4.folder, g4)
    t4 = tasks.create(dict(source='main', target='one', message='预算10取消真实运行', budget_tokens=10, budget_policy='pause'),
                      g4, desk4.catalog.stamp())
    desk4.tasks.save(t4)
    j4 = Job(desk4, {}, g4, tree=t4)
    def fake_turn(local, msg, empty_dir, ctx):
        ctx['usage'] = dict(input_tokens=6, output_tokens=4, cached_tokens=0)
        j4.cancel.set()
        return json.dumps(dict(result='旧回复应被丢弃')), 's1', 'ok'
    with patch('orchestra.runtime.turn', side_effect=fake_turn):
        j4.run()
    saved4 = desk4.tasks.load(t4['id'])
    assert saved4['status'] == '已取消' and saved4['finished'] is True, saved4['status']
    assert saved4['in_tokens'] + saved4['out_tokens'] == 10
    assert not any(n.get('budget_reply') for n in saved4['nodes'])
    assert '旧回复应被丢弃' not in json.dumps(saved4, ensure_ascii=False)

    # 预算 11 对照正常完成
    t5 = tasks.create(dict(source='main', target='one', message='预算11对照', budget_tokens=11, budget_policy='pause'),
                      g4, desk4.catalog.stamp())
    desk4.tasks.save(t5)
    j5 = Job(desk4, {}, g4, tree=t5)
    def ok_turn(local, msg, empty_dir, ctx):
        ctx['usage'] = dict(input_tokens=6, output_tokens=4, cached_tokens=0)
        return json.dumps(dict(result='预算充足完成')), 's1', 'ok'
    with patch('orchestra.runtime.turn', side_effect=ok_turn):
        j5.run()
    assert desk4.tasks.load(t5['id'])['status'] == '已完成'


# ----------------------------------------------------------------------
# 03: 被驳回同版成果不能交付
# ----------------------------------------------------------------------
def check_03_rejected_artifact(tmp: Path):
    g, _ = _basic_graph(tmp / 'p03', mount=False)
    _add_api_profile(g)
    g['rooms'][1].update(profile='p_api', mode='controlled')
    desk = _make_desk(tmp / 'p03_desk', g)
    g = _load_graph(desk)
    t = tasks.create(dict(source='main', target='one', message='创建成果并提交审核通过后再交付'), g, desk.catalog.stamp())
    desk.tasks.save(t)
    art = artifacts.create(desk.tasks, task_id=t['id'], node_id=t['nodes'][0]['id'],
                           room_id='one', name='方案.md', content='初稿内容', status='待审')
    rejected = artifacts.review(desk.tasks, artifact_id=art['id'], task_id=t['id'],
                                reviewer_room='two', verdict='reject', notes='缺少关键依据')
    assert rejected['status'] == '已驳回' and rejected['review_verdict'] == 'reject' and rejected['delivered'] == 0

    # 驳回稿直接 deliver / mark_status('已交付') / mark_status('待审') 全部被拒
    for fn in (
        lambda: artifacts.deliver(desk.tasks, art['id'], t['id']),
        lambda: artifacts.mark_status(desk.tasks, art['id'], t['id'], '已交付'),
        lambda: artifacts.mark_status(desk.tasks, art['id'], t['id'], '待审'),
    ):
        try:
            fn()
            raise AssertionError('驳回稿不应允许流转')
        except ValueError:
            pass
    after_try = artifacts.get(desk.tasks, art['id'], task_id=t['id'])
    assert after_try['status'] == '已驳回' and after_try['delivered'] == 0

    # 主管在运行时直接 submit_final_result(artifact_id=rejected) -> 判部分完成，成果仍为已驳回
    j = Job(desk, {}, g, tree=t)
    seq = [json.dumps(dict(tool='submit_final_result', args=dict(message='直接交付', artifact_id=art['id'])))]
    with patch('orchestra.runtime.turn', side_effect=lambda *a, **k: (seq.pop(0) if seq else json.dumps(dict(result='尝试交付')), 's1', 'ok')):
        j.run()
    saved = desk.tasks.load(t['id'])
    assert saved['status'] == '部分完成', saved['status']
    assert artifacts.get(desk.tasks, art['id'], task_id=t['id'])['status'] == '已驳回'
    assert artifacts.get(desk.tasks, art['id'], task_id=t['id'])['delivered'] == 0

    # 修订新版本并审核通过后可以交付
    v2 = artifacts.create(desk.tasks, task_id=t['id'], node_id=t['nodes'][0]['id'],
                          room_id='one', name='方案.md', content='修订后完整内容', parent=art['id'], status='待审')
    artifacts.review(desk.tasks, artifact_id=v2['id'], task_id=t['id'],
                     reviewer_room='two', verdict='approve', notes='审核通过')
    delivered = artifacts.deliver(desk.tasks, v2['id'], t['id'], require_approved=True)
    assert delivered['status'] == '已交付' and delivered['review_verdict'] == 'approve' and delivered['delivered'] == 1


# ----------------------------------------------------------------------
# 04: 一次性定时任务持久化与重启对账
# ----------------------------------------------------------------------
def check_04_timer_crash_recovery(tmp: Path):
    g, _ = _basic_graph(tmp / 'p04', mount=False)
    folder = tmp / 'p04_hub'
    desk, hub = _make_hub(folder, g)
    desk.paused = True
    hub.main.paused = True
    scope = hub.schedule_scope(desk, g, 'one')
    timer = dict(id='tm_once_1', canvas='default', target='one', message='一次性巡检',
                 minutes=1, once=True, next=time.time() - 5, scope=scope)
    hub._save_timers([timer])
    hub.main.paused = False
    desk.paused = False

    # 模拟在“计划已删除、任务尚未写入”的精确边界进程中止
    with patch.object(hub, '_dispatch_pending_timer', side_effect=RuntimeError('模拟进程中止')):
        hub._tick_timer(timer)
    assert hub.pending_dispatches and hub.timers == []

    # 重启新 Hub，自动对账应恰好生成 1 个任务且无重复
    desk2 = Desk(folder)
    hub2 = Hub(desk2)
    hub2.tick()
    with desk2.tasks.open() as db:
        cnt = db.execute('SELECT count(*) FROM tasks').fetchone()[0]
    assert cnt == 1, f'重启对账后应有 1 个任务，实际 {cnt}'
    assert hub2.pending_dispatches == []

    # 重复执行同 trigger_id 不应创建第二个任务
    with desk2.tasks.open() as db:
        tid = db.execute('SELECT trigger_id FROM schedule_dispatches').fetchone()[0]
    dup_task = desk2.tasks.dispatched_task(tid)
    assert dup_task
    hub2._save_pending_dispatches([dict(
        trigger_id=tid, timer_id='tm_once_1', canvas='default',
        target='one', message='一次性巡检', once=True, scope=scope, created=time.time(),
    )])
    hub2._reconcile_timer_dispatches()
    with desk2.tasks.open() as db:
        cnt2 = db.execute('SELECT count(*) FROM tasks').fetchone()[0]
    assert cnt2 == 1, f'重复对账不应重复创建任务，实际 {cnt2}'


# ----------------------------------------------------------------------
# 05: 插话动态更新有效要求、撤销优先、冲突不自动重做
# ----------------------------------------------------------------------
def check_05_effective_requirements(tmp: Path):
    g, _ = _basic_graph(tmp / 'p05', mount=False)
    t = tasks.create(dict(source='main', target='one', message='请整理说明，并运行单元测试'), g, 'v1')
    root = t['nodes'][0]
    # 中途新增合法 JSON 要求 -> {broken} 被拒
    root['instructions'] = [dict(id='i1', source='main', message='只输出合法 JSON')]
    ledger = dict(tool_calls=[], succeeded_tools=[], distinct_worker_targets={}, distinct_worker_names=[], artifacts=[])
    r1 = verifier.verify_completion(t, root, '{broken}', ledger, g)
    assert not r1['ok'] and any('JSON' in x for x in r1['gaps'])

    # 再撤销 JSON 与测试要求 -> 不再按旧要求补办
    root['instructions'].append(dict(id='i2', source='main', message='撤销 JSON 格式要求，不要运行测试'))
    r2 = verifier.verify_completion(t, root, '普通文本说明已整理完毕，内容完整。', ledger, g)
    assert r2['ok'], f'撤销后不应再拦截：{r2}'

    # 冲突检测 -> 不自动重做
    t_conf = tasks.create(dict(source='main', target='one', message='请只输出合法 JSON'), g, 'v1')
    rc = t_conf['nodes'][0]
    rc['instructions'] = [dict(id='c1', source='main', message='只输出纯文本')]
    r3 = verifier.verify_completion(t_conf, rc, 'hello', ledger, g)
    assert not r3['ok'] and r3['can_auto_repair'] is False and any('冲突' in x for x in r3['gaps'])

    # _llm_verify prompt 包含最新补充指示
    _add_api_profile(g)
    g['rooms'][1]['profile'] = 'p_api'
    desk = _make_desk(tmp / 'p05_desk', g)
    g_live = _load_graph(desk)
    t_rev = tasks.create(dict(source='main', target='one', message='撰写说明'), g_live, desk.catalog.stamp())
    t_rev['nodes'][0]['instructions'] = [dict(id='s1', source='main', message='取消 JSON 格式要求')]
    t_rev['nodes'][0]['profile'] = 'p_api'
    desk.tasks.save(t_rev)
    j = Job(desk, {}, g_live, tree=t_rev)
    captured = []
    def fake_call(n, local, prompt, ctx, retries, **kw):
        captured.append(prompt)
        return json.dumps(dict(reply=json.dumps({'pass': True, 'missing': []}))), 's', 'ok'
    with patch.object(j, 'call', side_effect=fake_call):
        j._llm_verify(t_rev['nodes'][0], '结果文本', ledger, independent=False)
    assert captured and '取消 JSON 格式要求' in captured[0]


# ----------------------------------------------------------------------
# 06: 改完任何文件（含 .toml/.txt 及跨员工）都使旧测试失效
# ----------------------------------------------------------------------
def check_06_stale_tests(tmp: Path):
    # 主管先测，开发再改 config.py -> 失效
    calls_cross = [
        dict(node='n1', tool='run_test', args=dict(name='_a_check.py', _write_epoch=0), output='退出码 0', ok=True),
        dict(node='n2', tool='write_file', args=dict(path='config.py', _write_epoch=1), output='已写入', ok=True),
    ]
    failed, stale, _ = acceptance.check_runs(calls_cross, tree=dict(write_epoch=1))
    assert not failed and stale

    # 单员工改 .toml / .txt -> 同样失效
    for ext in ('settings.toml', 'notes.txt'):
        calls = [
            dict(node='n1', tool='run_test', args=dict(name='_a_check.py', _write_epoch=0), output='退出码 0', ok=True),
            dict(node='n1', tool='write_file', args=dict(path=ext, _write_epoch=1), output='已写入', ok=True),
        ]
        _, stale2, _ = acceptance.check_runs(calls, tree=dict(write_epoch=1))
        assert stale2, f'修改 {ext} 后应使旧测试失效'

    # 先改后测 -> 有效通过
    calls_ok = [
        dict(node='n1', tool='write_file', args=dict(path='notes.txt', _write_epoch=1), output='已写入', ok=True),
        dict(node='n1', tool='run_test', args=dict(name='_a_check.py', _write_epoch=1), output='退出码 0', ok=True),
    ]
    failed3, stale3, passed3 = acceptance.check_runs(calls_ok, tree=dict(write_epoch=1))
    assert not failed3 and not stale3 and passed3


# ----------------------------------------------------------------------
# 07: 测试覆盖对象校验
# ----------------------------------------------------------------------
def check_07_test_coverage(tmp: Path):
    g, _ = _basic_graph(tmp / 'p07', mount=False)
    rec_good = {**acceptance.test_receipt('run_program', dict(program='pytest', arguments=['test_good.py'])),
                **acceptance.test_coverage('run_program', dict(program='pytest', arguments=['test_good.py']))}
    rec_bad = {**acceptance.test_receipt('run_program', dict(program='pytest', arguments=['test_bad.py'])),
               **acceptance.test_coverage('run_program', dict(program='pytest', arguments=['test_bad.py']))}
    rec_all = {**acceptance.test_receipt('run_program', dict(program='pytest', arguments=[])),
               **acceptance.test_coverage('run_program', dict(program='pytest', arguments=[]))}
    t = tasks.create(dict(source='main', target='one', message='运行 pytest test_bad.py 并确保通过'), g, 'v1')
    ledger_wrong = dict(
        tool_calls=[dict(node=t['nodes'][0]['id'], tool='run_program', args=rec_good, output='退出码 0', ok=True)],
        succeeded_tools=['run_program', 'run_test'], distinct_worker_targets={}, distinct_worker_names=[], artifacts=[],
    )
    r_wrong = verifier.verify_completion(t, t['nodes'][0], '测试已通过', ledger_wrong, g)
    assert not r_wrong['ok'] and any('test_bad.py' in x for x in r_wrong['gaps']), r_wrong

    ledger_right = dict(ledger_wrong, tool_calls=[dict(node=t['nodes'][0]['id'], tool='run_program', args=rec_bad, output='退出码 0', ok=True)])
    assert verifier.verify_completion(t, t['nodes'][0], '测试已通过', ledger_right, g)['ok']

    ledger_all = dict(ledger_wrong, tool_calls=[dict(node=t['nodes'][0]['id'], tool='run_program', args=rec_all, output='退出码 0', ok=True)])
    assert verifier.verify_completion(t, t['nodes'][0], '测试已通过', ledger_all, g)['ok']


# ----------------------------------------------------------------------
# 08: 读错文件与无读取记录拦截
# ----------------------------------------------------------------------
def check_08_read_target(tmp: Path):
    g, ws = _basic_graph(tmp / 'p08', level=1)
    (ws / 'a.txt').write_text('alpha', 'utf-8')
    (ws / 'b.txt').write_text('beta', 'utf-8')
    t1 = tasks.create(dict(source='main', target='one', message='查看 a.txt 并汇报内容'), g, 'v1')
    l_wrong = dict(
        tool_calls=[dict(node=t1['nodes'][0]['id'], tool='read_file', args=dict(folder='D1', path='b.txt'), output='beta', ok=True)],
        succeeded_tools=['read_file'], distinct_worker_targets={}, distinct_worker_names=[], artifacts=[],
    )
    r1 = verifier.verify_completion(t1, t1['nodes'][0], '内容是 beta', l_wrong, g)
    assert not r1['ok'] and any('a.txt' in x for x in r1['gaps']), r1

    t2 = tasks.create(dict(source='main', target='one', message='读取 a.txt 并汇报内容'), g, 'v1')
    l_none = dict(tool_calls=[], succeeded_tools=[], distinct_worker_targets={}, distinct_worker_names=[], artifacts=[])
    r2 = verifier.verify_completion(t2, t2['nodes'][0], '已完成', l_none, g)
    assert not r2['ok'] and any('a.txt' in x for x in r2['gaps']), r2

    l_ok = dict(
        tool_calls=[dict(node=t2['nodes'][0]['id'], tool='read_file', args=dict(folder='D1', path='a.txt', complete=True), output='alpha', ok=True)],
        succeeded_tools=['read_file'], distinct_worker_targets={}, distinct_worker_names=[], artifacts=[],
    )
    assert verifier.verify_completion(t2, t2['nodes'][0], '内容是 alpha', l_ok, g)['ok']


# ----------------------------------------------------------------------
# 09: 格式错误文件被拒且不记为成功经验
# ----------------------------------------------------------------------
def check_09_json_file_and_experience(tmp: Path):
    g, ws = _basic_graph(tmp / 'p09', level=2)
    g['rooms'][1]['mode'] = 'controlled'
    g['rooms'][1]['profile'] = 'p_api'
    _add_api_profile(g)
    bad_file = ws / 'result.json'
    bad_file.write_text('{broken}', 'utf-8')
    sha_bad = files_flow.version(bad_file.read_bytes())

    desk = _make_desk(tmp / 'p09_desk', g)
    g = _load_graph(desk)
    t = tasks.create(dict(source='main', target='one', message='写入 result.json，要求合法 JSON，须包含字段 "id"'), g, 'v1')
    n = t['nodes'][0]
    n.update(provider='api', profile='p_api', method_steps=['write_file'], file_versions={workspace.version_key(bad_file.resolve()): sha_bad})
    n['evidence'] = [['write_file', dict(folder='D1', path='result.json', after_sha=sha_bad, _write_epoch=1), '已写入', True]]
    t['write_epoch'] = 1
    ledger = verifier.build_ledger(t, desk.tasks, {r['id']: r for r in g['rooms']})
    report = verifier.verify_completion(t, n, '已写入 result.json', ledger, g)
    assert not report['ok'] and report.get('evidence_failed') is True, report

    t.update(status='部分完成', finished=True, completion_report=report)
    with desk.tasks.open() as db:
        experience.finish(db, t, g, time.time())
        succ = db.execute('SELECT COALESCE(SUM(successes),0) FROM experience').fetchone()[0]
    assert succ == 0, f'格式错误文件不应计入成功经验，实际 {succ}'

    # 写入合法 JSON 且含 id -> 通过
    good_text = '{"id": 1}'
    bad_file.write_text(good_text, 'utf-8')
    sha_good = files_flow.version(bad_file.read_bytes())
    n['file_versions'] = {workspace.version_key(bad_file.resolve()): sha_good}
    n['evidence'] = [['write_file', dict(folder='D1', path='result.json', after_sha=sha_good, _write_epoch=2), '已写入', True]]
    t['write_epoch'] = 2
    t['finished'] = False
    ledger2 = verifier.build_ledger(t, desk.tasks, {r['id']: r for r in g['rooms']})
    r2 = verifier.verify_completion(t, n, '已写入 result.json', ledger2, g)
    assert r2['ok'], r2


# ----------------------------------------------------------------------
# 10 & 19: 路径规范化顺序版本 + 重命名后不要求临时文件存在
# ----------------------------------------------------------------------
def check_10_and_19_versions_and_rename(tmp: Path):
    g, ws = _basic_graph(tmp / 'p10', level=2)
    f = ws / 'demo.txt'
    t = tasks.create(dict(source='main', target='one', message='写入 demo.txt'), g, 'v1')
    n = t['nodes'][0]
    sha1 = files_flow.version(b'v1')
    sha2 = files_flow.version(b'v2')
    sha3 = files_flow.version(b'v3')
    f.write_bytes(b'v3')
    n['file_versions'] = {workspace.version_key(f.resolve()): sha3}
    # 省略/填写/省略 D1 连续写入三版
    n['evidence'] = [
        ['write_file', dict(folder='', path='demo.txt', after_sha=sha1), '已写入', True],
        ['write_file', dict(folder='D1', path='demo.txt', after_sha=sha2), '已写入', True],
        ['write_file', dict(folder='', path='demo.txt', after_sha=sha3), '已写入', True],
    ]
    ledger = verifier.build_ledger(t, None, {r['id']: r for r in g['rooms']})
    r_ok = verifier.verify_completion(t, n, '已写入 demo.txt', ledger, g)
    assert r_ok['ok'], f'第 3 版在盘应通过：{r_ok}'

    # 回退到第 2 版应被拒绝
    f.write_bytes(b'v2')
    r_fail = verifier.verify_completion(t, n, '已写入 demo.txt', ledger, g)
    assert not r_fail['ok'], '回退到旧版本第 2 版应被拒绝'

    # 19: 写入 draft.txt 后重命名为 final.txt
    final_f = ws / 'final.txt'
    final_f.write_bytes(b'final-data')
    sha_final = files_flow.version(b'final-data')
    t19 = tasks.create(dict(source='main', target='one', message='写入 final.txt'), g, 'v1')
    n19 = t19['nodes'][0]
    n19['file_versions'] = {workspace.version_key(final_f.resolve()): sha_final}
    n19['evidence'] = [
        ['write_file', dict(folder='D1', path='draft.txt', after_sha=sha_final), '已写入', True],
        ['write_file', dict(folder='D1', path='final.txt', after_sha=sha_final), '已写入', True],
        ['delete_file', dict(folder='D1', path='draft.txt', before_sha=sha_final, after_sha='MISSING'), '已移除', True],
    ]
    l19 = verifier.build_ledger(t19, None, {r['id']: r for r in g['rooms']})
    r19 = verifier.verify_completion(t19, n19, '已写入 final.txt', l19, g)
    assert r19['ok'], f'重命名后不应要求 draft.txt 存在：{r19}'


# ----------------------------------------------------------------------
# 11: 主管统一答复不跨批次复用
# ----------------------------------------------------------------------
def check_11_batch_decisions(tmp: Path):
    g, _ = _basic_graph(tmp / 'p11', mount=False)
    _add_api_profile(g)
    g['rooms'][1].update(profile='p_api', mode='controlled')
    g['rooms'][2].update(profile='p_api', mode='controlled')
    g['rooms'].append(dict(id='three', name='设计', x=260, y=84, profile='p_api', agent=False, memory='', color='blue'))
    g['edges'].append(['one', 'three'])
    g['relations'].append(dict(source='one', target='three', actions=['send', 'delegate', 'supervise']))
    desk = _make_desk(tmp / 'p11_desk', g)
    g = _load_graph(desk)
    t = tasks.create(dict(source='main', target='one', message='两批各自确认语言'), g, desk.catalog.stamp())
    parent = t['nodes'][0]
    parent['profile'] = 'p_api'
    c_cn = tasks.node('one', 'two', '国内版任务', parent=parent['id'], action='delegate')
    c_cn.update(batch=parent['id'], batch_id='batch_cn', consult=dict(kind='ask_user', question='用什么语言？', reviewer=parent['id'], trail=[]))
    c_en = tasks.node('one', 'three', '海外版任务', parent=parent['id'], action='delegate')
    c_en.update(batch=parent['id'], batch_id='batch_en', consult=dict(kind='ask_user', question='用什么语言？', reviewer=parent['id'], trail=[]))
    t['nodes'].extend([c_cn, c_en])
    desk.tasks.save(t)
    job = Job(desk, {}, g, tree=t)
    asked = []
    def fake_call(n, local, prompt, ctx, retries, **kw):
        asked.append(prompt)
        ans = 'answer_all:使用中文' if '国内版' in prompt else 'answer_all:使用英语'
        return json.dumps(dict(reply=ans)), 's', 'ok'
    with patch.object(job, 'call', side_effect=fake_call):
        decisions.resolve(job, c_cn)
        decisions.resolve(job, c_en)
    assert len(asked) == 2, f'跨批次不应复用统一答复，实际询问 {len(asked)} 次'
    assert any('中文' in s for s in c_cn['steps'])
    assert any('英语' in s for s in c_en['steps'])


# ----------------------------------------------------------------------
# 12: 仅接收不能作为已完成前置工作
# ----------------------------------------------------------------------
def check_12_receive_only_blocks_downstream(tmp: Path):
    g, _ = _basic_graph(tmp / 'p12', mount=False)
    g['rooms'].append(dict(id='three', name='设计', x=260, y=84, profile='demo', agent=False, memory='', color='blue'))
    g['edges'].append(['one', 'three'])
    g['relations'].append(dict(source='one', target='three', actions=['send', 'delegate']))
    desk = _make_desk(tmp / 'p12_desk', g)
    t = tasks.create(dict(source='main', target='one', message='先算总价再制作价签'), g, desk.catalog.stamp())
    parent = t['nodes'][0]
    n_calc = tasks.node('one', 'two', '计算总价', parent=parent['id'], action='delegate', alias='calc')
    n_calc.update(state='已接收', output='', batch=parent['id'])
    n_design = tasks.node('one', 'three', '制作价签', parent=parent['id'], action='delegate', alias='design', depends_on=[n_calc['id']])
    n_design.update(state='待处理', output='', batch=parent['id'])
    parent.update(state='等待并行子任务', waiting={'tool': 'dispatch_plan', 'args': {}}, waiting_batch=[n_calc['id'], n_design['id']])
    t['nodes'].extend([n_calc, n_design])
    desk.tasks.save(t)
    job = Job(desk, {}, g, tree=t)
    try:
        job.run_batch(parent)
        raise AssertionError('前置仅接收时下游应受阻')
    except RuntimeError as exc:
        assert '受阻' in str(exc)
    assert n_design['state'] == '受阻' and n_design.get('calls', 0) == 0


# ----------------------------------------------------------------------
# 13: 嵌套委派重启续办到叶节点并保留已完成兄弟分支
# ----------------------------------------------------------------------
def check_13_nested_delegation_resume(tmp: Path):
    g, _ = _basic_graph(tmp / 'p13', mount=False)
    g['rooms'][2]['delegate'] = True
    g['rooms'].append(dict(id='three', name='审查', x=260, y=84, profile='demo', agent=False, memory='', color='blue'))
    g['edges'].append(['one', 'three'])
    g['edges'].append(['two', 'three'])
    g['relations'].extend([
        dict(source='one', target='three', actions=['send', 'delegate']),
        dict(source='two', target='three', actions=['send', 'delegate']),
        dict(source='three', target='one', actions=['notice']),
        dict(source='three', target='two', actions=['notice']),
    ])
    desk, hub = _make_hub(tmp / 'p13_hub', g)
    g = _load_graph(desk)
    t = tasks.create(dict(source='main', target='one', message='并行后嵌套委派'), g, desk.catalog.stamp())
    root = t['nodes'][0]
    sib_done = tasks.node('one', 'three', '兄弟已完成', parent=root['id'], action='delegate')
    sib_done.update(state='已完成', output='兄弟结果OK', calls=1, batch=root['id'])
    branch = tasks.node('one', 'two', '串行分支父', parent=root['id'], action='delegate')
    branch.update(state='等待子任务', waiting={'tool': 'request_task', 'args': {}}, batch=root['id'])
    leaf = tasks.node('two', 'three', '叶节点任务', parent=branch['id'], action='delegate')
    leaf.update(state='已中断', error='关闭中断', output='')
    root.update(state='等待并行子任务', waiting={'tool': 'dispatch_parallel', 'args': {}}, waiting_batch=[sib_done['id'], branch['id']])
    t['nodes'].extend([sib_done, branch, leaf])
    t.update(status='已中断', current=leaf['id'])
    desk.tasks.save(t)

    # 通过 Hub retry 恢复，保留兄弟分支并直接驱动叶节点
    with patch.object(hub, 'start', return_value={'id': t['id']}) as mock_start:
        hub.control(desk, dict(op='retry', id=t['id'], rev=t['rev']))
    resumed_tree = mock_start.call_args[0][2]
    resumed_leaf = next(n for n in resumed_tree['nodes'] if n['id'] == leaf['id'])
    resumed_sib = next(n for n in resumed_tree['nodes'] if n['id'] == sib_done['id'])
    assert resumed_leaf['state'] == '待处理'
    assert resumed_sib['state'] == '已完成' and resumed_sib['output'] == '兄弟结果OK'
    assert resumed_tree['current'] == root['id']

    # 执行 run_batch 应下潜到叶节点并完成整批，而不重跑兄弟分支
    resumed_tree['run'] = 'run_p13'
    job = Job(desk, {}, g, tree=resumed_tree)
    called_msgs = []
    def fake_turn(local, msg, *a, **k):
        called_msgs.append(msg)
        return json.dumps(dict(result='叶节点完成')), 's', 'ok'
    with patch('orchestra.runtime.turn', side_effect=fake_turn):
        job.run_batch(next(n for n in resumed_tree['nodes'] if n['id'] == root['id']))
    assert len(called_msgs) >= 1 and any('叶节点任务' in m for m in called_msgs)
    assert not any('兄弟已完成' in m for m in called_msgs)


# ----------------------------------------------------------------------
# 14: 暂停期间冻结排队计时且不占槽位
# ----------------------------------------------------------------------
def check_14_pause_freezes_queue(tmp: Path):
    key = ('p45_pause_test', 'slot')
    paused_flag = [False]
    hold = threading.Event()
    entered = threading.Event()
    errors = []

    def holder():
        with scheduler.acquire(key, limit=1, timeout=5):
            entered.set()
            hold.wait(2.5)

    def waiter():
        try:
            with scheduler.acquire(key, limit=1, timeout=0.6, paused=lambda: paused_flag[0]):
                pass
        except Exception as exc:
            errors.append(exc)

    t_hold = threading.Thread(target=holder)
    t_hold.start()
    assert entered.wait(2)
    time.sleep(0.1)
    paused_flag[0] = True
    t_wait = threading.Thread(target=waiter)
    t_wait.start()
    # 暂停 0.9 秒超过 waiter 的 0.6 秒超时
    time.sleep(0.9)
    paused_flag[0] = False
    scheduler.wake()
    hold.set()
    t_hold.join(timeout=3)
    t_wait.join(timeout=3)
    assert not errors, f'暂停期间不应超时：{errors}'


# ----------------------------------------------------------------------
# 15: 压缩重试重新组装更短输入
# ----------------------------------------------------------------------
def check_15_compacted_retry_shorter(tmp: Path):
    g, _ = _basic_graph(tmp / 'p15', mount=False)
    _add_api_profile(g)
    g['rooms'][1].update(profile='p_api', mode='controlled')
    desk = _make_desk(tmp / 'p15_desk', g)
    g = _load_graph(desk)
    t = tasks.create(dict(source='main', target='one', message='整理超长步骤，保留关键结论'), g, desk.catalog.stamp())
    n = t['nodes'][0]
    n.update(profile='p_api', provider='codex',
             instructions=[dict(id='ins1', source='main', message='最新指示：务必保留汇总编号')],
             steps=['步骤明细-' + ('X' * 2400) for _ in range(4)])
    t['run'] = 'run_p15'
    desk.tasks.save(t)
    j = Job(desk, {}, g, tree=t)
    prompts = []
    def fake_turn(local, msg, *a, **k):
        prompts.append(msg)
        if len(prompts) == 1:
            raise RuntimeError('context length exceeded: maximum context length')
        return json.dumps(dict(result='压缩后完成')), 's2', 'ok'
    with patch('orchestra.runtime.turn', side_effect=fake_turn):
        res, _ = j.execute(n, areas.effective(g, j.rooms['one']), dict(provider='codex', history=[]), 'always', [], '【附件说明】')
    assert len(prompts) == 2
    assert len(prompts[1]) < len(prompts[0]), f'压缩重试输入应缩短：{len(prompts[1])} vs {len(prompts[0])}'
    assert '【附件说明】' in prompts[1]
    assert '最新指示：务必保留汇总编号' in prompts[1]
    assert (res.get('result') or res.get('reply')) == '压缩后完成', res


# ----------------------------------------------------------------------
# 16: read_result 顺序分页 29 页不误报空转，重复同页仍防重
# ----------------------------------------------------------------------
def check_16_pagination_loop_guard(tmp: Path):
    node = dict(id='n1', message='分页读取', calls=0)
    for page in range(29):
        node['calls'] += 1
        off = page * 100
        out = f'历史资料 R123，字符 {off}:{off + 100}/3000（不代表当前版本或新执行）\n第{page}页内容'
        verdict = loop_guard.observe(node, 'read_result', dict(id='R123', offset=off, limit=100), out)
        assert verdict['action'] == 'continue', f'第 {page} 页不应误报空转：{verdict}'
    # 重复读同一页应触发纠偏
    node_dup = dict(id='n2', message='重复读', calls=0)
    actions = []
    for _ in range(8):
        node_dup['calls'] += 1
        out = '历史资料 R123，字符 0:100/3000（不代表当前版本或新执行）\n相同内容'
        actions.append(loop_guard.observe(node_dup, 'read_result', dict(id='R123', offset=0, limit=100), out)['action'])
    assert any(a in ('guide', 'stop') for a in actions), f'重复同页应触发防重：{actions}'


# ----------------------------------------------------------------------
# 17: 独立复核调用归属审查人，不建议归档活跃审查人
# ----------------------------------------------------------------------
def check_17_active_reviewer_not_archived(tmp: Path):
    g, _ = _basic_graph(tmp / 'p17', mount=False)
    g['rooms'][1].update(name='主管', profile='p_api')
    g['rooms'][2].update(name='审查人', profile='p_api')
    _add_api_profile(g)
    desk = _make_desk(tmp / 'p17_desk', g)
    g = _load_graph(desk)
    for i in range(5):
        t = tasks.create(dict(source='main', target='one', message=f'任务 {i}'), g, desk.catalog.stamp())
        t.update(status='已完成', finished=True, calls=2)
        t['nodes'][0].update(state='已完成', calls=2, profile='p_api')
        t['run'] = f'run_{i}'
        desk.tasks.save(t, start=True, end=True, turn='api', turn_node=t['nodes'][0]['id'],
                        turn_profile='p_api', turn_room='one', turn_stats=(10, 10, 10, 5, 5, 0, 0.0, 0))
        with desk.tasks.open() as db:
            desk.tasks._insert_turn(db, t['run'], t['nodes'][0]['id'], 'api', time.time(), 'p_api', 'two', (10, 10, 10, 5, 5, 0, 0.0, 0))
    summary = metrics.summarize(desk.tasks, g, dict(rows=[]))
    by_room = {r['id']: r for r in summary['rooms']}
    assert by_room['one']['calls'] == 5 and by_room['two']['calls'] == 5, by_room
    diag = org_advisor.diagnose(desk.tasks, g, dict(rows=[]), limit=20)
    archived = [x['room_id'] for x in diag['idle'] if x.get('archive')]
    assert 'two' not in archived, f'活跃审查人不应被建议归档：{diag["idle"]}'


# ----------------------------------------------------------------------
# 20: 结构化读取回执不从文件正文推断失败
# ----------------------------------------------------------------------
def check_20_body_prefix_not_failure(tmp: Path):
    g, ws = _basic_graph(tmp / 'p20', level=1)
    f = ws / 'guide.txt'
    f.write_text('权限不足时的操作指南：请先联系管理员。', 'utf-8')
    room = areas.effective(g, g['rooms'][1])
    res = workspace.execute(room, 'read_file', dict(folder='D1', path='guide.txt'), lambda *a: True)
    assert verifier.successful('read_file', res) is True


# ----------------------------------------------------------------------
# 21: A->B->A 恢复后全文缓存不滞留旧基线 B
# ----------------------------------------------------------------------
def check_21_aba_baseline(tmp: Path):
    g, ws = _basic_graph(tmp / 'p21', level=2)
    f = ws / 'doc.txt'
    f.write_text('content A', 'utf-8')
    room = areas.effective(g, g['rooms'][1])
    desk = _make_desk(tmp / 'p21_desk', g)
    t = tasks.create(dict(source='main', target='one', message='ABA测试'), g, desk.catalog.stamp())
    n = t['nodes'][0]
    n['file_versions'] = {}
    res_a = workspace.execute(room, 'read_file', dict(folder='D1', path='doc.txt'), lambda *a: True, file_versions=n['file_versions'])
    work_state.remember(desk.tasks, t, n, room, 'read_file', dict(folder='D1', path='doc.txt'), res_a)
    # 模拟改为 B 并读取（编辑基线变为 B）
    f.write_text('content B', 'utf-8')
    workspace.execute(room, 'read_file', dict(folder='D1', path='doc.txt'), lambda *a: True, file_versions=n['file_versions'])
    # 再恢复原 A（时间戳和大小通过 _current 匹配回 A 的缓存）
    f.write_text('content A', 'utf-8')
    cached_row = n['work_index'][-1]
    cached_row['stamp'] = work_state._stamp(f.resolve())
    # 基线仍为 B，全文 reuse 必须返回 None 以回落真实读取
    assert work_state.reuse(desk.tasks, t, n, room, dict(folder='D1', path='doc.txt')) is None
    # 真实重读后即可合法 edit_file
    workspace.execute(room, 'read_file', dict(folder='D1', path='doc.txt'), lambda *a: True, file_versions=n['file_versions'])
    edited = workspace.execute(room, 'edit_file', dict(folder='D1', path='doc.txt', edits=[dict(oldText='content A', newText='content C')]),
                               lambda *a: True, revision_store=desk.tasks,
                               revision_meta=dict(task_id=t['id'], node_id=n['id'], room_id='one'),
                               file_versions=n['file_versions'])
    assert '已完成' in edited and f.read_text('utf-8') == 'content C'


# ----------------------------------------------------------------------
# 22: 并行复审第二项无效时不篡改第一项已通过成果
# ----------------------------------------------------------------------
def check_22_parallel_review_atomic(tmp: Path):
    g, _ = _basic_graph(tmp / 'p22', mount=False)
    g['rooms'].append(dict(id='three', name='审查二', x=260, y=84, profile='demo', agent=False, memory='', color='blue'))
    g['edges'].append(['one', 'three'])
    g['relations'].append(dict(source='one', target='three', actions=['review']))
    desk = _make_desk(tmp / 'p22_desk', g)
    g = _load_graph(desk)
    t = tasks.create(dict(source='main', target='one', message='并行复审'), g, desk.catalog.stamp())
    n = t['nodes'][0]
    n.update(profile='demo', provider='demo')
    t['run'] = 'run_p22'
    desk.tasks.save(t)
    art = artifacts.create(desk.tasks, task_id=t['id'], node_id=n['id'], room_id='one', name='交付.md', content='ok')
    artifacts.review(desk.tasks, artifact_id=art['id'], task_id=t['id'], reviewer_room='two', verdict='approve', notes='good')
    j = Job(desk, {}, g, tree=t)
    calls = [
        json.dumps(dict(tool='dispatch_parallel', args=dict(items=[
            dict(target='开发', message='复审1', action='review', artifact_id=art['id']),
            dict(target='不存在的员工', message='复审2', action='review'),
        ]))),
        json.dumps(dict(result='终止')),
    ]
    with patch('orchestra.runtime.turn', side_effect=lambda *a, **k: (calls.pop(0), 's', 'ok')):
        j.execute(n, areas.effective(g, j.rooms['one']), dict(provider='demo', history=[]), 'always', [], '')
    assert artifacts.get(desk.tasks, art['id'], task_id=t['id'])['status'] == '已通过'


# ----------------------------------------------------------------------
# 23: 降权仅重绑定后同步清理旧等待授权状态
# ----------------------------------------------------------------------
def check_23_rebind_clears_approval_wait(tmp: Path):
    g, _ = _basic_graph(tmp / 'p23', level=3)
    t = tasks.create(dict(source='main', target='one', message='待授权任务'), g, 'v1')
    root = t['nodes'][0]
    root.update(state='等待授权', live_op='等待授权')
    t.update(status='等待授权', approval=dict(id='ap1', title='审批', detail='d', owner=root['id'], call='c'))
    g['areas'][0]['level'] = 1
    org_adjust.rebind(t, g, 'v1')
    assert t['status'] == '已中断'
    assert root['state'] == '已中断'
    assert root.get('live_op') != '等待授权'


# ----------------------------------------------------------------------
# 24: OIT 课程和进度查询能力变更进入差异摘要
# ----------------------------------------------------------------------
def check_24_oit_capability_diff(tmp: Path):
    g, _ = _basic_graph(tmp / 'p24', mount=False)
    g['rooms'][1]['bridge'] = False
    t = tasks.create(dict(source='main', target='one', message='查询能力变更'), g, 'v1')
    g['rooms'][1]['bridge'] = True
    diff = org_adjust.diff_scope(t, g, 'v1')
    assert diff['changed'] and diff['escalated'] and diff['summary'], diff
    assert any('courses' in s or 'OIT' in s for s in diff['summary']), diff

    # 旧快照缺 oit_tools/bridge 字段时有明确提示
    del t['org_snapshot']['rooms']['one']['oit_tools']
    del t['org_snapshot']['rooms']['one']['bridge']
    diff_old = org_adjust.diff_scope(t, g, 'v1')
    assert any('旧记录' in s or '能力明细' in s for s in diff_old['summary']), diff_old


# ----------------------------------------------------------------------
# 25: OIT 自检统一为高风险，自动同意不放行
# ----------------------------------------------------------------------
def check_25_run_test_critical(tmp: Path):
    assert capabilities.risk('run_test', dict(name='_orchestra_check.py')) == 'critical'
    g, _ = _basic_graph(tmp / 'p25', mount=False)
    desk, hub = _make_hub(tmp / 'p25_hub', g)
    g = _load_graph(desk)
    hub.auto_approve = True
    t = tasks.create(dict(source='main', target='one', message='自检'), g, desk.catalog.stamp())
    n = t['nodes'][0]
    n['pending'] = dict(tool='run_test', args=dict(name='_orchestra_check.py'))
    desk.tasks.save(t)
    j = Job(desk, {}, g, tree=t)
    j.local.node_id = n['id']
    try:
        j.approve('运行 OIT 自检', 'python checks/_orchestra_check.py')
        raise AssertionError('自动同意不应放行高风险 run_test')
    except Exception:
        assert desk.tasks.load(t['id'])['status'] == '等待授权'


# ----------------------------------------------------------------------
# 26: 双目录同名文件写入中断后返回完整脱敏恢复详情
# ----------------------------------------------------------------------
def check_26_recovery_detail(tmp: Path):
    d1, d2 = tmp / 'p26' / 'd1', tmp / 'p26' / 'd2'
    d1.mkdir(parents=True); d2.mkdir(parents=True)
    (d2 / 'same.txt').write_text('old secret body', 'utf-8')
    g = board.initial()
    g['rooms'][1].update(name='主管', profile='demo')
    g['areas'] = [dict(id='a1', name='双区', x=-300, y=0, w=600, h=300, folders=[str(d1), str(d2)], level=2, color='jade')]
    desk = _make_desk(tmp / 'p26_desk', g)
    t = tasks.create(dict(source='main', target='one', message='写 D2'), g, desk.catalog.stamp())
    n = t['nodes'][0]
    n['pending'] = dict(tool='write_file', args=dict(folder='D2', path='same.txt', content='SUPER_SECRET_BODY'))
    desk.tasks.save(t)
    j = Job(desk, {}, g, tree=t)
    j.local.node_id = n['id']
    j._begin_effect('写入 · same.txt')
    detail = desk.tasks.details(t['id'], graph=g)
    rec = detail['state']['recovery']
    assert rec and rec['targets'][0]['folder'] == 'D2' and rec['targets'][0]['path'] == 'same.txt'
    assert rec['targets'][0]['expected_sha']
    assert 'SUPER_SECRET_BODY' not in json.dumps(rec, ensure_ascii=False)


# ----------------------------------------------------------------------
# 28: 受阻自动清空不重复扫描，状态恢复后唤醒完成清空
# ----------------------------------------------------------------------
def check_28_clear_blocked_backoff(tmp: Path):
    g, _ = _basic_graph(tmp / 'p28', mount=False)
    g['rooms'][1].update(auto_clear=True, auto_clear_minutes=1, paused=True)
    desk, hub = _make_hub(tmp / 'p28_hub', g)
    with desk.tasks.open() as db:
        db.execute("INSERT INTO clear_jobs VALUES('one','t1',?,'')", (time.time() - 10,))
    scans = []
    orig = hub._clear_sessions
    def spy(*a, **kw):
        scans.append(1)
        return orig(*a, **kw)
    hub._clear_sessions = spy
    for _ in range(4):
        hub.tick(background=True)
    # 暂停态在首轮即登记为 paused，连 _clear_sessions 都不会扫
    assert len(scans) == 0 and ('default', 'one') in hub.clear_blocked
    # 解暂停后主动唤醒清空
    g_live = _load_graph(desk)
    g_live['rooms'][1]['paused'] = False
    board.update(desk.folder, g_live)
    hub._wake_canvas('default', 'one')
    hub.tick(background=True)
    with desk.tasks.open() as db:
        left = db.execute("SELECT count(*) FROM clear_jobs WHERE room='one'").fetchone()[0]
    assert left == 0


# ----------------------------------------------------------------------
# 29: 取消冷却任务也遵守 80 条缓存上限
# ----------------------------------------------------------------------
def check_29_cache_trim_on_cancel(tmp: Path):
    g, _ = _basic_graph(tmp / 'p29', mount=False)
    desk, hub = _make_hub(tmp / 'p29_hub', g)
    for i in range(80):
        t = tasks.create(dict(source='main', target='one', message=f'done-{i}'), g, desk.catalog.stamp())
        t.update(status='已完成', finished=True)
        desk.tasks.save(t)
        hub._put_finished_state(desk, t['id'], tasks.public(t))
    cool_ids = []
    for i in range(3):
        tc = tasks.create(dict(source='main', target='one', message=f'cool-{i}'), g, desk.catalog.stamp())
        tc.update(status='冷却重试中', resume_at=time.time() + 300)
        desk.tasks.save(tc)
        desk.states[tc['id']] = tasks.public(tc)
        cool_ids.append(tc['id'])
    for cid in cool_ids:
        hub.control(desk, dict(op='cancel', id=cid))
    assert len(desk.states) == 80, f'缓存应裁剪为 80，实际 {len(desk.states)}'
    with desk.tasks.open() as db:
        total = db.execute('SELECT count(*) FROM tasks').fetchone()[0]
    assert total == 83


# ----------------------------------------------------------------------
# 30: inbox 未读数走索引，不随已读历史全表扫描
# ----------------------------------------------------------------------
def check_30_inbox_index(tmp: Path):
    g, _ = _basic_graph(tmp / 'p30', mount=False)
    g['relations'].append(dict(source='one', target='main', actions=['notice']))
    desk = _make_desk(tmp / 'p30_desk', g)
    where, args = desk.tasks._mail_filter(g)
    with desk.tasks.open() as db:
        for i in range(36):
            db.execute('INSERT INTO inbox VALUES(?,?,?,?,?,?,1)', (f'm{i}', 't', 'one', '通知', 'hi', time.time()))
        plan = ' '.join(str(r) for r in db.execute('EXPLAIN QUERY PLAN SELECT count(*) FROM inbox WHERE seen=0 AND ' + where, args).fetchall())
    assert 'SEARCH inbox USING' in plan and 'SCAN inbox' not in plan, plan


def check_env_pycache_isolation(tmp: Path):
    ws = tmp / 'env_ws'
    ws.mkdir(parents=True)
    mod = ws / 'sample_mod.py'
    test_f = ws / 'test_sample.py'
    code_ok = 'def val():\n    return 1\n'
    code_bad = 'def val():\n    return 2\n'
    assert len(code_ok) == len(code_bad)
    mod.write_text(code_ok, 'utf-8')
    test_f.write_text(
        'import unittest, sample_mod\n'
        'class T(unittest.TestCase):\n'
        '    def test_ok(self):\n'
        '        self.assertEqual(sample_mod.val(), 1)\n',
        'utf-8',
    )
    room = dict(id='one', level=5, mounts=[str(ws)])
    r1 = project_tools.execute(room, 'project_test', dict(action='run', runner='unittest', target='test_sample.py'), lambda *a: True)
    assert r1.metadata['exit_code'] == 0, f'首次 unittest 应通过：{r1}'
    # 立即同秒等长改坏
    mod.write_text(code_bad, 'utf-8')
    os.utime(mod, None)
    r2 = project_tools.execute(room, 'project_test', dict(action='run', runner='unittest', target='test_sample.py'), lambda *a: True)
    assert r2.metadata['exit_code'] != 0, f'同秒等长改动后复测应失败：{r2}'


# ----------------------------------------------------------------------
# 01, 18, 27: 真实前端 JS 行为检查（Node + Playwright）
# ----------------------------------------------------------------------
def check_frontend_01_18_27(tmp: Path):
    node = shutil.which('node')
    if not node:
        print('跳过前端检查：未安装 Node')
        return
    # 用轻量 jsdom/vm 无法覆盖跨窗口，直接复用 Playwright；无浏览器则报错提示
    script = r'''
const fs = require('fs');
const assert = require('assert');
const office = fs.readFileSync('orchestra/office.js', 'utf8');
const studio = fs.readFileSync('orchestra/studio.js', 'utf8');
const spaces = fs.readFileSync('orchestra/spaces.js', 'utf8');

// 静态行为契约检查 + 关键逻辑断言
assert(office.includes('const boundCanvas = appState.canvas'), '01: open_chat 未绑定原画布');
assert(office.includes('const boundRevision = g.revision'), '01: open_chat 未绑定原版本');
assert(office.includes('activeChatGuard = markStaleIfNeeded'), '01: 缺切换即时停发守卫');
assert(office.includes('canvas: boundCanvas, source: \'main\', target, message: text, revision: boundRevision'), '01: 发送未显式绑定原画布');
assert(!office.includes("wfChannel?.postMessage({ type: 'select_canvas'"), '18: 不应再广播 select_canvas');
assert(office.includes('wfPopup.postMessage({ type: \'select_canvas\''), '18: 应定向 postMessage 给原工作台');
assert(studio.includes('m.targetWindow===windowId'), '18: 工作台应按 targetWindow 过滤');
assert(studio.includes("$('room')?.open||$('profiles')?.open||$('area')?.open"), '18: switchTo 应保护未保存编辑弹窗');
assert(studio.includes('recoveryText(j)'), '26: 恢复弹窗应展示工作区别名/路径/摘要');
assert(spaces.includes('const rawDraft = draft.value') && spaces.includes('draft.value === rawDraft'), '27: 发送成功仅清理未变更草稿');
console.log('FRONTEND_STATIC_OK');
'''
    proc = subprocess.run([node, '-e', script], cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0 and 'FRONTEND_STATIC_OK' in proc.stdout, proc.stderr + proc.stdout

    # 尝试跑真实 Playwright 交互探针（01、18、27），复用本机 Edge/Chromium 与 NODE_PATH
    env = dict(os.environ)
    modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    if modules.is_dir():
        env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
    pw_check = subprocess.run([node, '-e', "require('playwright')"], cwd=ROOT, env=env, capture_output=True)
    assert pw_check.returncode == 0, '未找到 playwright 模块（含 codex-runtimes NODE_PATH）'
    probe_js = tmp / 'p45_ui_probe.js'
    probe_js.write_text(r'''
const { chromium } = require('playwright');
const http = require('http');
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const root = process.argv[2];

const mime = { '.html':'text/html; charset=utf-8', '.js':'application/javascript; charset=utf-8', '.css':'text/css; charset=utf-8' };
const server = http.createServer((req, res) => {
  const url = (req.url || '/').split('?')[0];
  const file = url === '/' || url === '/office' ? 'office.html' : url === '/workflow' ? 'index.html' : url.slice(1);
  const full = path.join(root, 'orchestra', file);
  if (fs.existsSync(full)) {
    res.setHeader('Content-Type', mime[path.extname(full)] || 'application/octet-stream');
    res.end(fs.readFileSync(full));
  } else { res.statusCode = 404; res.end(''); }
});

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  let browser;
  for (const ch of ['msedge', 'chromium', undefined]) {
    try {
      browser = await chromium.launch(ch ? { channel: ch, headless: true } : { headless: true });
      break;
    } catch {}
  }
  if (!browser) throw Error('未找到可用的 Edge/Chromium 浏览器');
  try {
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    const sent = [];
    let delayQueue = false;
    let releaseQueue = null;
    let queueStarted = null;
    await page.route('**/api', async route => {
      const body = JSON.parse(route.request().postData() || '{}');
      const op = body.op;
      const canvas = body.canvas || 'A';
      if (op === 'office_get') {
        return route.fulfill({ json: {
          canvas, canvas_name: canvas, board_revision: 1, canvases: [{id:'A',name:'画布A'},{id:'B',name:'画布B'}],
          rooms: [{id:'emp',name: canvas==='A'?'甲':'乙',room:'public',busy:false}],
          state: { current:'public', spaces:{public:{name:'公共区'}}, actor:{xy:[0.4,0.5],facing:[0,1],posture:'stand',seat_id:'',pose_mode:'idle'}, layout:{room_w_m:10,room_d_m:8,items:[]} },
          unread:0, tasks_active:0, tasks_total:0, attention:0, workflow_open:false,
        }});
      }
      if (op === 'board') {
        return route.fulfill({ json: { history_epoch: 1, available: ['demo'], catalog: { rows: [], presets: {}, version: 'v1' }, paused: false, system_defaults: {}, board: {
          revision: 1, rooms:[{id:'main',name:'main',x:0,y:-100,profile:'',agent:false,color:'jade',memory:''},{id:'emp',name:canvas==='A'?'甲':'乙',x:0,y:80,profile:'demo',agent:false,color:'jade',memory:''}], edges:[['main','emp']], profiles:[{id:'demo',name:'demo',provider:'demo',model:'',instruction:''}], relations:[], areas:[]
        }}});
      }
      if (op === 'jobs') return route.fulfill({ json: { ids: [], jobs: [], system_defaults: {}, history_epoch: 1, paused: false, before: Date.now()/1000 } });
      if (op === 'history') return route.fulfill({ json: [] });
      if (op === 'history_epoch') return route.fulfill({ json: 1 });
      if (op === 'queue') {
        sent.push(body);
        if (delayQueue) {
          queueStarted?.();
          await new Promise(r => { releaseQueue = r; });
        }
        return route.fulfill({ json: { id: 'j1' } });
      }
      return route.fulfill({ json: {} });
    });

    await page.goto(base + '/office#tok');
    await page.waitForTimeout(300);
    // 01: 打开 A 直聊，切到 B，点发送必须停发且保留草稿
    await page.evaluate(() => openToolDialog('open_chat', 'emp'));
    await page.waitForSelector('dialog[open] textarea');
    await page.fill('dialog[open] textarea', '给甲的私信');
    await page.evaluate(() => { appState.canvas = 'B'; appState.rooms = [{id:'emp',name:'乙',room:'public'}]; activeChatGuard?.(); });
    await page.click('dialog[open] button.primary');
    await page.waitForTimeout(150);
    assert.strictEqual(sent.length, 0, '01: 切到画布 B 后不应发送 A 的消息');
    assert.strictEqual(await page.inputValue('dialog[open] textarea'), '给甲的私信', '01: 草稿必须保留');

    // 27: 同室对话延迟回包期间输入 second，first 成功后 second 必须保留
    await page.evaluate(() => { document.querySelector('dialog[open]').close(); appState.canvas = 'A'; appState.rooms = [{id:'emp',name:'甲',room:'public'}]; });
    delayQueue = true;
    const startedPromise = new Promise(r => { queueStarted = r; });
    await page.evaluate(() => roomChat('public', 'emp', false));
    await page.waitForSelector('dialog[open] textarea');
    await page.fill('dialog[open] textarea', 'first');
    await page.click('dialog[open] button.primary');
    await startedPromise;
    await page.fill('dialog[open] textarea', 'second');
    releaseQueue?.();
    await page.waitForTimeout(150);
    assert.strictEqual(sent.length, 1);
    assert.strictEqual(sent[0].message, 'first');
    assert.strictEqual(await page.inputValue('dialog[open] textarea'), 'second', '27: 新输入 second 不得被清空');

    // 18: 双工作台窗口 W1（绑定）与 W2（无关且正在编辑员工姓名），广播/定向切画布不影响 W2
    const w2 = await ctx.newPage();
    await w2.goto(base + '/workflow#tok');
    await w2.waitForTimeout(300);
    const w2Origin = await w2.evaluate(() => {
      const dlg = document.getElementById('room');
      const nameInput = document.getElementById('roomName');
      nameInput.value = '未保存的新姓名';
      dlg.showModal();
      const ch = new BroadcastChannel('orchestra_workflow');
      ch.postMessage({ type: 'select_canvas', canvas: 'B' });
      ch.close();
      return { name: nameInput.value, open: dlg.open };
    });
    await w2.waitForTimeout(200);
    const w2After = await w2.evaluate(() => ({
      name: document.getElementById('roomName').value,
      open: document.getElementById('room').open,
      canvas: typeof canvasId !== 'undefined' ? canvasId : '',
    }));
    assert.strictEqual(w2After.open, true, '18: W2 编辑弹窗不应被关闭');
    assert.strictEqual(w2After.name, '未保存的新姓名', '18: W2 未保存员工姓名不得丢失');
    await w2.close();
    console.log('PLAYWRIGHT_01_18_27_OK');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(err => { console.error(err); process.exit(1); });
''', 'utf-8')
    pw_res = subprocess.run([node, str(probe_js), str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True)
    assert pw_res.returncode == 0 and 'PLAYWRIGHT_01_18_27_OK' in pw_res.stdout, pw_res.stderr + pw_res.stdout


def main():
    with tempfile.TemporaryDirectory(prefix='p45_') as base:
        tmp = Path(base)
        tests = [
            ('02 取消竞态', check_02_cancel_race),
            ('03 驳回稿禁交付', check_03_rejected_artifact),
            ('04 定时任务崩溃对账', check_04_timer_crash_recovery),
            ('05 插话有效要求', check_05_effective_requirements),
            ('06 共享工作区测试失效', check_06_stale_tests),
            ('07 测试对象覆盖校验', check_07_test_coverage),
            ('08 读取目标核对', check_08_read_target),
            ('09 格式错误不计成功经验', check_09_json_file_and_experience),
            ('10/19 路径顺序版本与重命名', check_10_and_19_versions_and_rename),
            ('11 统一答复不跨批', check_11_batch_decisions),
            ('12 仅接收阻止下游', check_12_receive_only_blocks_downstream),
            ('13 嵌套委派续办', check_13_nested_delegation_resume),
            ('14 暂停冻结排队计时', check_14_pause_freezes_queue),
            ('15 压缩重试缩短输入', check_15_compacted_retry_shorter),
            ('16 正常分页不误报空转', check_16_pagination_loop_guard),
            ('17 活跃审查人防归档', check_17_active_reviewer_not_archived),
            ('20 结构化读取回执', check_20_body_prefix_not_failure),
            ('21 ABA基线恢复', check_21_aba_baseline),
            ('22 并行复审原子性', check_22_parallel_review_atomic),
            ('23 降权清理等待授权', check_23_rebind_clears_approval_wait),
            ('24 OIT能力变更摘要', check_24_oit_capability_diff),
            ('25 OIT自检高风险统一', check_25_run_test_critical),
            ('26 双目录脱敏恢复详情', check_26_recovery_detail),
            ('28 受阻自动清空退避', check_28_clear_blocked_backoff),
            ('29 取消冷却裁剪缓存', check_29_cache_trim_on_cancel),
            ('30 收件箱未读索引', check_30_inbox_index),
            ('环境风险 pycache隔离', check_env_pycache_isolation),
            ('前端 01/18/27', check_frontend_01_18_27),
        ]
        for label, fn in tests:
            fn(tmp)
            print(f'P45 {label} OK')
    print('P45 ALL CHECKS OK')


if __name__ == '__main__':
    main()
