"""P49 离线检查：多次超限恢复、折叠保留末尾报错/结论、统一折叠门槛、重启/跨模型接替与写入幂等防重。"""
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import context_assembler, runtime, subtask_results, tasks, work_state, workspace
from _orchestra_p14_check import setup_org, tool, wait_task


def check_folding():
    # Bug 08：普通长工具输出折叠时保留头部、关键报错/结论行与尾部
    long_out = ('启动检查开始，加载模块配置……\n' * 15) + 'Traceback: AssertionError 核心校验失败\n' + ('中间冗余日志。\n' * 20) + '最终结论：第 3 项未通过，需修复偏移量。'
    step_err = json.dumps(['read_file', {'path': 'a.py'}, long_out], ensure_ascii=False)
    step_sub = json.dumps(['dispatch_parallel', {'items': []}, json.dumps([
        {'id': 'abc123', 'target': 'two', 'room': '员工-1', 'state': '已完成', 'output': '长正文' * 200}
    ], ensure_ascii=False)], ensure_ascii=False)
    tail = [json.dumps(['list_files', {}, 'ok'])]
    folded, changed = runtime._compact_steps([step_err, step_sub, *tail], threshold=0, keep=1)
    assert changed and len(folded) == 4
    assert 'AssertionError' in folded[1] and '需修复偏移量' in folded[1], folded[1]
    assert '员工-1' in folded[2] and 'abc123' in folded[2], folded[2]

    # Bug 17：fold 使用 Token 门槛，大中文步骤能提前对齐折叠
    node = {'steps': [json.dumps(['read_file', {'path': f'{i}.py'}, '中' * 1000]) for i in range(10)]}
    out_steps, did = work_state.fold(node, 4000, runtime._compact_steps)
    assert did and any(s.startswith('（已按规则自动折叠 ') for s in out_steps)


def check_write_reference(root):
    folder = root / 'write'
    folder.mkdir()
    room = dict(id='boss', mounts=[str(folder)], level=2)
    store = tasks.Store(root)
    node = tasks.node('main', 'boss', '写入并核对页面')
    node.update(tool_names=list(workspace.tools(room, False)), file_versions={})
    tree = dict(id='test', nodes=[node], workspace_epoch=0, scheduled=False)
    body = '<html>' + '单行长文' * 2500 + '完整尾页</html>'
    call = tool('write_file', path='index.html', content=body)
    args = call['args']
    meta = dict(task_id='test', node_id=node['id'], room_id='boss')
    output = workspace.execute(room, 'write_file', args, lambda *a: True, store, meta, file_versions=node['file_versions'])
    ident = work_state.remember(store, tree, node, room, 'write_file', args, output)
    work_state.receipt(node, call, output, after_sha=output.after_sha, ok=True, write_epoch=1)
    node['steps'].append(json.dumps(['write_file', args, output], ensure_ascii=False))
    ctx = context_assembler.assemble(tree, node, room, window=272000)
    assert ident and body not in ctx['message'] and 'read_result ' + ident in ctx['message']
    assert 'index.html' in ctx['message'] and output.after_sha in ctx['message'] and str(output) in ctx['message']
    assert ctx['report']['step_trimmed_chars'] > 9000 and body in node['steps'][0]
    assert node['evidence'][0][1]['after_sha'] == output.after_sha
    # 重新载入、历史折叠后回查正文；不是重新读取文件，不得替代读后写校验。
    tree = json.loads(json.dumps(tree))
    node = tree['nodes'][0]
    node['steps'], _ = runtime._compact_steps(node['steps'] + ['后续工作'], threshold=0, keep=1)
    assert 'read_result ' + ident in work_state.context(tree, node, room, 32000)
    page = work_state.open_result(store, tree, node, room, dict(id=ident, offset=9800))
    assert page.endswith(body[9800:]) and not hasattr(page, 'complete')
    assert not work_state.remember(store, tree, node, room, 'write_file', dict(args, content='合并前草稿'), output)
    for revoked in (True, False):
        if revoked:
            node['tool_names'].remove('read_file')
        else:
            node['tool_names'].append('read_file')
            (folder / 'index.html').write_text('新版本', 'utf8')
        try:
            work_state.open_result(store, tree, node, room, dict(id=ident))
        except ValueError:
            pass
        else:
            raise AssertionError('撤权或外改后仍可读取历史正文')
        assert ident not in work_state.context(tree, node, room, 32000)
    work_state.clear(store, tree)
    assert node['evidence'][0][1]['after_sha'] == output.after_sha
    print('P49 写入正文按版本回查、跨重启折叠、三方合并和撤权保护、清缓存保留验收证据 OK')


def check_multi_overflow_and_handoff(root):
    hub, graph = setup_org(root)
    call_idx = 0
    seen_msgs = []
    # 在第 1、3、5 轮各触发一次 context_limit（Bug 12：成功后必须重置标记，后续再次超限仍可恢复）
    def model(chat, msg, folder, ctx):
        nonlocal call_idx
        call_idx += 1
        seen_msgs.append(msg)
        if call_idx in (1, 3, 5):
            raise RuntimeError('context_length_exceeded: maximum context window reached')
        if call_idx == 2:
            return json.dumps(tool('list_connections'), ensure_ascii=False), 'mock', 'mock'
        if call_idx == 4:
            return json.dumps(tool('read_whiteboard'), ensure_ascii=False), 'mock', 'mock'
        return json.dumps(dict(result='三次超限后依然成功交付'), ensure_ascii=False), 'mock', 'mock'

    try:
        req = dict(op='queue', source='main', target='one', revision=graph['revision'], message='长任务超限测试', reset=True)
        with patch('orchestra.runtime.turn', side_effect=model):
            tid = hub.request(req)['id']
            wait_task(hub, tid)
        tree = hub.main.tasks.load(tid)
        assert tree['status'] == '已完成' and '三次超限' in tree['nodes'][0]['output']
        assert call_idx == 6
        assert not tree['nodes'][0].get('compacted_retry')
        assert not tree['nodes'][0].get('context_retry_count')

        # 重启/跨模型（32K -> 8K）同构 L0-L5 上下文重建，保留成果、已读、阶段计划与幂等防重记录
        boss = tree['nodes'][0]
        child = tasks.node('one', 'two', '设计方案', parent=boss['id'], action='delegate')
        child['state'] = '已完成'
        subtask_results.record_output(child, '员工完整方案：' + '设计要点。' * 180)
        tree['nodes'].append(child)
        tree['work_plan'] = dict(stages=[dict(title='整合方案', status='进行中', note='等待汇总')], revision=1, updated=1.0)
        boss['succeeded_calls'] = {'fp_write_1': {'output': '已写入 a.py', 'after_sha': 'abc'}}
        boss['steps'].extend([json.dumps(['read_file', {'path': f's{i}.py'}, 'x' * 2000]) for i in range(6)])
        hub.main.tasks.save(tree)
        reloaded = hub.main.tasks.load(tid)
        rb = reloaded['nodes'][0]
        assert rb['succeeded_calls']['fp_write_1']['after_sha'] == 'abc'
        res_8k = context_assembler.assemble(reloaded, rb, {'id': 'one', 'level': 0, 'mounts': []},
                                            window=8000, scale=1.0, rooms={'two': {'name': '员工-1'}})
        assert '整合方案' in res_8k['message'] and '员工-1' in res_8k['message']
        assert res_8k['report']['window'] == 8000
    finally:
        hub.close()


if __name__ == '__main__':
    check_folding()
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p49-'))
    try:
        check_write_reference(root)
        check_multi_overflow_and_handoff(root)
        print('Orchestra P49 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
