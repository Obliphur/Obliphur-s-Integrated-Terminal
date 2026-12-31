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
    for program, reused in ((run, True), (tool('git', action='status'), False),
                             (tool('project_test', action='run'), False)):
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
    batch()
    retest()
    plan()
    folder = Path(tempstore.mkdtemp('misc', prefix='orchestra-convergence-'))
    try:
        live(folder)
    finally:
        shutil.rmtree(folder)
