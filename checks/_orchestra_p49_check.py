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


def check_active_sources(root):
    folder = root / 'sources'
    folder.mkdir()
    room = dict(id='boss', mounts=[str(folder)], level=1, compact_percent=7)
    store = tasks.Store(root)
    names = [f'B{i}.txt' for i in range(1, 5)]
    node = tasks.node('main', 'boss', '逐一读取 D1 目录中的 ' + '、'.join(names) + '，汇总结论')
    node.update(tool_names=['read_file', 'read_result'], file_versions={})
    tree = dict(id='docs', nodes=[node], scheduled=False, calls=5)
    for i, name in enumerate(names):
        args = dict(folder='D1', path=name)
        body = '无关背景材料。' * 220 + f'\n结论：指标{i}必须保留。\n' + '普通资料。' * 240
        (folder / name).write_text(body, 'utf8')
        out = workspace.execute(room, 'read_file', args, lambda *a: True, file_versions=node['file_versions'])
        work_state.remember(store, tree, node, room, 'read_file', args, out)
        work_state.receipt(node, dict(tool='read_file', args=args), out, ok=True)
        node['steps'].append(json.dumps(['read_file', args, out], ensure_ascii=False))
    def check(ctx):
        assert all(ctx['message'].count(f'指标{i}必须保留') == 1 for i in range(4)), ctx['report']
        assert ctx['report']['layers_tokens']['L3'] <= ctx['report']['budgets']['L3']
    # 模拟超窗恢复，核对裁剪时的关键原句和回查权限。
    full = context_assembler._render(tree, node, room, window=48000, recovery=True)
    check(full)
    # 活跃资料也不得突破阈值；能放下时才恢复全文。
    assert full['report']['condensed_reads'] and full['report']['layers_tokens']['L3'] < 3360
    wide = context_assembler.assemble(tree, node, room, window=320000)
    check(wide)
    assert not wide['report']['condensed_reads']
    short = context_assembler._render(tree, node, room, window=16000, recovery=True)
    check(short)
    assert short['report']['condensed_reads'] > 0
    node['steps'], _ = runtime._compact_steps(node['steps'], threshold=0, keep=1)
    tree = json.loads(json.dumps(tree))
    node = tree['nodes'][0]
    node['steps'] = node['steps'][-1:]  # 更早的快照摘要已淘汰，仅剩版本索引
    saved = json.dumps(node)
    def build(**kw):
        return context_assembler._render(tree, node, room, window=48000, store=store, recovery=True, **kw)
    ctx = build()
    check(ctx)
    assert ctx['report']['restored_reads'] == 3 and json.dumps(node) == saved
    assert '指标0' not in build(auto_compact=False)['message']
    tight = build(max_chars=900)
    assert not tight['report']['restored_reads'] and len(tight['step_text']) < 900
    # 回填受当前授权与任务归属限制；更改挂载或清除文件基线不能命中。
    assert not context_assembler._render(tree, node, dict(room, level=0), window=48000, store=store,recovery=True)['report']['restored_reads']
    versions = node.pop('file_versions')
    assert not build()['report']['restored_reads']
    node['file_versions'] = versions
    assert not context_assembler._render(dict(tree, id='other'), node, room, window=48000, store=store,recovery=True)['report']['restored_reads']
    (folder / names[0]).write_text('新版本', 'utf8')
    assert '指标0' not in build()['message'] and '指标1' in build()['message']
    node['tool_names'] = ['read_file']
    assert not build()['report']['restored_reads']
    node['tool_names'].append('read_result')
    work_state.clear(store, tree)
    assert not build()['report']['restored_reads']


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


def check_finished_read(root):
    folder = root / 'review'
    folder.mkdir()
    room = dict(id='boss', mounts=[str(folder)], level=2)
    store = tasks.Store(root)
    node = tasks.node('main', 'boss', '核对页面，再写文档')
    node.update(tool_names=list(workspace.tools(room, False)), file_versions={}, calls=1)
    stages = [dict(title='核对接口', status='进行中'), dict(title='写文档', status='待办')]
    tree = dict(id='review', nodes=[node], work_plan=dict(stages=stages), scheduled=False, calls=1)
    body = '<!doctype html>\n' + '<div>静态页面</div>\n' * 800 + '完整正文末端'
    (folder / 'index.html').write_text(body, 'utf8')
    args = dict(folder='D1', path='index.html')

    def record(out):
        work_state.remember(store, tree, node, room, 'read_file', args, out)
        work_state.receipt(node, dict(tool='read_file', args=args), out, ok=True)
        node['steps'].append(json.dumps(['read_file', args, out], ensure_ascii=False))

    def assemble(**options):
        return context_assembler.assemble(tree, node, room, window=1000000, **options)

    out = workspace.execute(room, 'read_file', args, lambda *a: True, file_versions=node['file_versions'])
    record(out)
    node['steps'].append('阶段进度 1/2 · 仅展示文字不代表阶段完成')
    assert node['steps'][0] in assemble()['step_text']
    stages[0].update(status='已完成', note='接口一致')
    stages[1].update(status='进行中')
    assert node['steps'][0] in assemble()['step_text']  # 同批读取尚未经模型核对
    tree = json.loads(json.dumps(tree))
    node, stages = tree['nodes'][0], tree['work_plan']['stages']
    tree['calls'] = node['calls'] = 2
    saved = json.dumps(node, ensure_ascii=False)
    ctx = assemble()
    assert not ctx['report']['condensed_reads'] and node['steps'][0] in ctx['message']
    assert '完整正文末端' in ctx['message'] and '接口一致' in ctx['message']
    assert '全文已读，当前版本已核验' in ctx['message']
    assert '全文已读，当前版本已核验' in assemble(auto_compact=False)['message']
    assert out.version in ctx['step_text'] and 'index.html' in ctx['step_text'] and 'read_file' in ctx['step_text']
    assert json.dumps(node, ensure_ascii=False) == saved
    assert node['steps'][0] in assemble(auto_compact=False)['step_text']
    args2 = dict(id=node['work_index'][0]['id'], offset=300, limit=11000)
    recalled = work_state.open_result(store, tree, node, room, args2)
    work_state.remember(store, tree, node, room, 'read_result', args2, recalled)
    node['steps'].append(json.dumps(['read_result', args2, recalled], ensure_ascii=False))
    assert node['steps'][-1] in assemble()['step_text']
    stages[1].update(status='已完成', note='已核实')
    assert node['steps'][-1] in assemble()['step_text']
    tree['calls'] = node['calls'] = 3
    ctx = assemble()
    assert not ctx['report']['condensed_reads'] and node['steps'][-1] in ctx['step_text']
    assert work_state.open_result(store, tree, node, room, args2) == recalled
    stages[1].update(status='进行中', on_success='write:D1/index.html')
    assert node['steps'][-1] in assemble()['step_text']
    assert node['steps'][0] in assemble()['step_text']
    stages[1].pop('on_success')
    stages[0].update(status='进行中')
    assert node['steps'][0] in assemble()['step_text']
    stages[0].update(status='已完成')
    again = work_state.reuse(store, tree, node, room, args)
    assert again == body and again.version == out.version
    record(again)
    tree['calls'] = node['calls'] = 3
    assert node['steps'][0] in assemble()['step_text']
    (folder / 'index.html').write_text('外部修改', 'utf8')
    assert work_state.reuse(store, tree, node, room, args) is None
    print('P49 阶段变化不重排历史，当前批次、回退、写入目标、同版复读与外改保护 OK')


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
        check_active_sources(root)
        check_write_reference(root)
        check_finished_read(root)
        check_multi_overflow_and_handoff(root)
        print('Orchestra P49 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
