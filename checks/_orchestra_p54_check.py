"""P54 离线检查，只使用合成任务和本地适配器替身。"""
from pathlib import Path
from unittest.mock import patch
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_assist as ai
from orchestra import agent_mode, context_assembler, engine, metering, protocol, tasks, telemetry
from _orchestra_registry_check import inventory


def sample():
    chat = dict(id='boss', provider='api', agent=False, memory='固定偏好',
                history=[dict(user='历史问题', answer='历史答复')])
    ctx = dict(tools=inventory(), policy='auto', info=dict(room='主管', folders={}),
               profile=dict(model='demo', protocol='openai', family='chatgpt'),
               notes='动态召回甲', _stage_id='S01', context_window_tokens=200000, _compact_limit=50000)
    return chat, ctx


def check_protocol():
    chat, ctx = sample()
    tools = dict(sorted(ctx['tools'].items()))
    with patch.object(engine, 'declarations', wraps=engine.declarations) as build:
        cost = engine.protocol_cost(chat, ctx, 1.)
        old = protocol.prompt(dict(ctx, tools=tools, notes=''))
        compact = protocol.prompt(dict(ctx, tools=tools, notes='', _wire_native=True))
        saved = metering.estimate(old) - metering.estimate(compact)
        assert saved > 0 and 'oldText' in old
        assert '不要默认启动 PowerShell' in compact and 'PowerShell' in agent_mode.INSTRUCTIONS
        ctx['tools'] = dict(reversed(ctx['tools'].items()))
        assert engine.protocol_cost(chat, ctx, 1.) == cost and build.call_count == 1
        ctx['tools'].pop('run_program')
        engine.protocol_cost(chat, ctx, 1.)
        assert build.call_count == 2 and '"name":"run_program"' not in ctx['_wire_tools'][1]
        ctx['_stage_id'] = 'S02'
        engine.protocol_cost(chat, ctx, 1.)
        assert build.call_count == 2  # 只改计划编号不重建声明
        assert '自主决定是否规划' in compact and '继续分工' not in compact
        ctx['profile']['protocol'] = 'anthropic'
        engine.protocol_cost(chat, ctx, 1.)
        assert build.call_count == 3 and 'input_schema' in ctx['_wire_tools'][1]
    print('合成工具目录，协议预留', cost, '省去重复说明约', saved, 'Token')


def check_fallback():
    chat, ctx = sample()
    calls = []

    def send(cfg, system, messages, **options):
        calls.append(system)
        if len(calls) == 1:
            assert '_native_adapter' in cfg
            cfg['_usage_sink'].append(dict(prompt_tokens=20))
            raise ai.AIError('http', '服务商返回 400 不支持 tools')
        assert '_native_adapter' not in cfg and 'regex?:boolean' in system
        cfg['_usage_sink'].append(dict(prompt_tokens=30))
        return '完成'

    with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', side_effect=send):
        engine.turn(chat, '核对任务', ROOT, ctx)
    assert len(calls) == 2 and len(calls[0]) < len(calls[1])
    assert [r['prompt_tokens'] for r in ctx['usage_events']] == [20, 30]


def check_prefix():
    chat, ctx = sample()
    room = dict(id='boss', level=5)
    n = tasks.node('main', 'boss', '核对本阶段的全部要求。'*60)
    n.update(calls=3, steps=[json.dumps(['read_file',dict(path='a.py'),'回执正文'*80],ensure_ascii=False)])
    tree = dict(nodes=[n], calls=3, work_plan=dict(stages=[dict(id='S01', title='核对资料', status='进行中', note='')]))
    sent = []
    for text in ('动态召回甲','动态召回乙'):
        start = telemetry.start(ctx)
        ctx['notes'] = text
        proto = engine.protocol_cost(chat, ctx, 1.)
        out = context_assembler.assemble(tree, n, room, window=200000, protocol_tokens=proto,
                                         tools=ctx['tools'], delivery_note='保留本轮交付要求')
        assert out['report']['budgets']['protocol'] == proto
        ctx.update(_context_report=out['report'], _coverage_probes=out['coverage'],
                   _step_span=out['step_span'], _instruction_tail='\n补充指令：禁止写入')
        msg = out['message'] + ctx['_instruction_tail']
        with patch.object(ai, 'check_profile'), patch.object(ai, 'chat_messages', return_value='好') as send:
            engine.turn(chat, msg, ROOT, ctx)
        wire = send.call_args.args[2][-1]['content']
        assert wire.index('回执正文') < wire.index(text) < wire.index('保留本轮交付要求')
        assert wire.endswith(ctx['_instruction_tail']) and wire.count('历史答复') == 1
        sent.append(wire[:wire.index(text)])
        stats = ctx['_prompt_stats']
        assert stats['coverage']['kept_count'] == stats['coverage']['expected_count']
        telemetry.finish(tree, ctx, start, msg, '好')
    assert sent[0] == sent[1] and ctx['_turn_audit']['change'] == 'recall'
    assert ctx['_turn_audit']['anchor_chars'] > 500 and '回执正文' not in str(tree['diagnostics'])


def check_budget():
    n = tasks.node('main','one','检索资料')
    tree = dict(nodes=[n])
    n['tool_receipts'] = [dict(turn=1, tool='read_file') for _ in range(4)]
    n['steps'] = [json.dumps(['read_file',dict(path=f'a{i}.py'), '内容'*5000+f'末尾{i}'],ensure_ascii=False)
                  for i in range(4)]
    out = context_assembler.assemble(tree,n,dict(id='one', level=5),window=200000,protocol_tokens=22000)
    assert not out['report']['work_budget']
    for i in range(4):
        assert f'a{i}.py' in out['message'] and f'末尾{i}' in out['message'], out['message'][:160]
    n['tool_receipts'] += [dict(turn=2, tool='read_file') for _ in range(4)]
    assert context_assembler.assemble(tree,n,dict(id='one',level=5),window=200000,protocol_tokens=22000)['message'] == out['message']
    unc = context_assembler.assemble(tree,n,dict(id='one'),window=200000,auto_compact=False)
    assert all(raw in unc['message'] for raw in n['steps'])


if __name__ == '__main__':
    check_protocol()
    check_fallback()
    check_prefix()
    check_budget()
    print('Orchestra P54 OK')
