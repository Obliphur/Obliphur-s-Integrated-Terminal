"""P49 离线检查：多次超限恢复、折叠保留末尾报错/结论、统一折叠门槛、重启/跨模型接替与写入幂等防重。"""
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import context_assembler, runtime, subtask_results, tasks, work_state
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
        check_multi_overflow_and_handoff(root)
        print('Orchestra P49 OK')
    finally:
        shutil.rmtree(root, ignore_errors=True)
