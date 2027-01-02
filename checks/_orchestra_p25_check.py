"""离线验证客户端授权、工具选择和任务中心。"""
import hashlib
import json
from pathlib import Path
import shutil
import sys
from threading import Event
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import ai_assist as ai
import tempstore
from orchestra import board, engine, toolsets
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def check_tools(root):
    tools=dict(read_file='path',write_file='path,content',courses='')
    assert toolsets.select(dict(tool_plan='chat'),tools)=={}
    assert 'write_file' not in toolsets.select(dict(tool_plan='lookup'),tools)
    assert toolsets.select(dict(tool_plan='custom',tool_allow=['courses','run_program']),tools)=={'courses':''}
    spec=dict(command=sys.executable,args=['-m','orchestra.bridge'],tool='courses',description='课程')
    (root/'mcp_tools.json').write_text(json.dumps({'oit':spec}),'utf8')
    assert toolsets.registry(root)['oit']==spec
    assert '音乐' in toolsets.invoke(spec,{},Event(),15)
    chat=dict(provider='api',agent=False,memory='',history=[])
    ctx=dict(tools=tools,profile={'protocol':'openai'})
    calls=[]
    def respond(cfg,*args,**kwargs):
        calls.append('_native_adapter' in cfg)
        if calls[-1]:
            raise ai.AIError('http','服务商返回 422 functions unsupported')
        return 'OK'
    with patch.object(ai,'check_profile'), patch.object(ai,'chat_messages',respond):
        engine.turn(chat,'测试',root,ctx)
        engine.turn(chat,'继续',root,ctx)
        assert calls==[True,False,False]
        try:
            engine.turn(dict(chat,provider='agy'),'后台',root,{})
        except ValueError as e:
            assert '授权' in str(e)
        else:
            raise AssertionError('后台未授权客户端不应运行')


def check_bound_cli(root):
    desk=Desk(root/'bound')
    graph=board.initial()
    graph['rooms'][1].update(profile='oit:local',level=0,deny_files=True)
    graph=board.update(desk.folder,graph)
    hub=Hub(desk)
    try:
        def reply(chat,message,folder,ctx):
            assert chat['provider']=='agy' and ctx['authorized_cli']=='agy.exe'
            assert 'run_program' not in ctx['tools']
            return '{"result":"完成"}','session','模拟'
        with patch.object(hub.pool,'submit',side_effect=lambda f,*a:f(*a)), \
                patch.object(desk.catalog,'resolve',return_value=dict(preset='antigravity',command='agy.exe')), \
                patch.object(engine,'command_path',return_value='agy.exe'), \
                patch('orchestra.runtime.turn',side_effect=reply) as mocked:
            tid=hub.request(dict(op='queue',source='main',target='one',message='测试',revision=graph['revision']))['id']
            assert mocked.called and desk.states[tid]['status']=='已完成',desk.states[tid]
    finally:
        hub.close()


def check_cli_compaction(root):
    from ai_assist import ai_cli
    from orchestra import idle_context
    # 调用方超时后不再等待阻塞的 Windows 管道，也不重复启动或补发任务。
    release = Event()
    with patch.object(ai_cli, 'capabilities', side_effect=lambda profile: (release.wait(3), {'model': True})[1]) as probe:
        try:
            assert engine._agy_capabilities('blocked.exe', 0.05)['probe_timeout']
            assert engine._agy_capabilities('blocked.exe', 0.05)['probe_timeout']
            pending = engine._AGY_PROBES['blocked.exe']
        finally:
            release.set()
        assert pending.result(2) == {'model': True} and probe.call_count == 1
        assert 'blocked.exe' not in engine._AGY_PROBES
    for provider in ('agy', 'codex', 'claude'):
        for room, threshold in (({}, 12000), (dict(compact_percent=15), 7200)):
            chat = dict(provider=provider, sid='s', store={'room': dict(resumes=0)}, last_context_tokens=threshold-200)
            assert not idle_context.renew_session(chat, room, 48000, rebuild_tokens=199)
            assert idle_context.renew_session(chat, room, 48000, rebuild_tokens=200)
            assert not chat['store'] and 'sid' not in chat and 'last_context_tokens' not in chat
    for enabled in (True, False):
        desk = Desk(root / ('compact' if enabled else 'full'))
        graph = board.initial()
        graph['rooms'][1].update(profile='oit:local', level=0, auto_compact=enabled)
        graph['profile_limits'] = {'oit:local': dict(context_window_tokens=48000)}
        graph = board.update(desk.folder, graph)
        hub = Hub(desk)
        sessions = []

        def respond(cfg, system, messages, **kw):
            store = cfg['_session_store']
            resumed = bool(store.get('room'))
            sessions.append(resumed)
            # 首轮隐藏开销已超过阈值，下轮直接重建，不把固定开销用于校正倍率。
            store['room'] = dict(id='session', sig=hashlib.sha256(f'mock\n{system}'.encode()).hexdigest()[:16])
            cfg['_usage_sink'].append(dict(input_tokens=1000 if resumed else 20000, output_tokens=20,
                                           cache_read_tokens=36000 if resumed else 0))
            if len(sessions) == 4:
                assert '不可丢弃的任务原文' * 1500 in messages[-1]['content']
                return '{"result":"已收到完整原文"}'
            if len(sessions) == 1:
                return '{"tool":"get_task_status","args":{}}'
            if len(sessions) == 2:
                return '{"tool":"read_whiteboard","args":{}}'
            assert 'get_task_status' in messages[-1]['content'] and 'read_whiteboard' in messages[-1]['content']
            return '{"result":"已核对任务状态和白板"}'

        try:
            profile = dict(preset='antigravity', command='agy.exe', model='mock', protocol='cli')
            with (patch.object(hub.pool, 'submit', side_effect=lambda f,*a:f(*a)),
                  patch.object(desk.catalog, 'resolve', return_value=profile),
                  patch.object(engine, 'command_path', return_value='agy.exe'), patch.object(ai, 'check_profile'),
                  patch.object(ai_cli, 'capabilities', return_value={}) as caps,
                  patch.object(ai, 'chat_messages', respond)):
                req = dict(op='queue',source='main',target='one',message='核对状态及白板',revision=graph['revision'])
                tid = hub.request(req)['id']
                tree = desk.tasks.load(tid)
                assert tree['status'] == '已完成', tree.get('error')
                assert sessions == [False, not enabled, not enabled], sessions
                assert all(t['token_scale'] == 1 for t in tree['diagnostics']['turns'])
                events = desk.tasks.timeline(task_id=tid)
                assert sum(e['kind']=='auto_compacted' and '重建会话' in e['summary'] for e in events) == 2 * int(enabled)
                assert tree['diagnostics'].get('session_rebuilds', 0) == 2 * int(enabled)
                if enabled:
                    # 超过 12K 软阈值的固定任务仍应送达；超过 36K 可用窗口才拒绝，不计调用。
                    sent = desk.tasks.load(hub.request(dict(req, message='不可丢弃的任务原文' * 1500))['id'])
                    assert sent['status'] == '已完成' and sent['calls'] == 1 and len(sessions) == 4
                    blocked = desk.tasks.load(hub.request(dict(req, message='不可丢弃的任务原文' * 4100))['id'])
                    assert '本轮未发送' in blocked['error'] and not blocked.get('effect'), blocked['error']
                    assert len(sessions) == 4 and not blocked['calls'] and not blocked['total_tokens']
                    assert not blocked['nodes'][0].get('turn_inflight')
                sent_count = len(sessions)
                caps.return_value = {'probe_failed': True}
                failed = desk.tasks.load(hub.request(req)['id'])
                assert not failed.get('effect') and '参数检测失败' in failed['error'] and len(sessions)==sent_count, failed['error']
                caps.return_value = {'probe_timeout': True, 'probe_failed': True}
                failed = desk.tasks.load(hub.request(req)['id'])
                assert not failed.get('effect') and '参数检测超时' in failed['error'] and len(sessions)==sent_count
                assert failed['diagnostics']['unsent_probes'] == 1 and not failed['diagnostics']['prompt_chars']
        finally:
            hub.close()


def check_tasks(root):
    desk=Desk(root/'desk')
    # 老版本的 true 仅表示常规申请；升级后须重新选择新的范围。
    (desk.folder/'canvas'/'auto_approve.json').write_text('true', encoding='utf8')
    graph=board.initial()
    graph['profiles'].append(dict(id='cli',provider='codex',model='',name='模拟',instruction=''))
    graph['rooms'][1].update(profile='cli',mode='native')
    board.update(desk.folder,graph)
    hub=Hub(desk)
    def api(op,**kw):
        return hub.request(dict(op=op,**kw))
    def queue():
        return api('queue',source='main',target='one',message='测试任务',revision=graph['revision'])['id']
    try:
        with patch.object(hub.pool,'submit',side_effect=lambda f,*a:f(*a)), \
                patch.object(engine,'command_path',return_value='codex.exe'), \
                patch('orchestra.runtime.turn',side_effect=[('{"tool":"get_task_status","args":{}}','abc','模拟'),
                                                            ('{"result":"结束"}','abc','模拟'),
                                                            ('{"tool":"remember","args":{"scope":"work","message":"记录"}}','abc','模拟')]) as mocked:
            a=queue()
            assert desk.states[a]['finished'] and mocked.call_count==2,desk.states[a]
            b=queue()
            assert '工作记忆' in desk.states[b]['approval']['title'] and mocked.call_count==3
            summary=api('jobs',view='summary')
            assert all('events' not in j for j in summary['jobs'])
            delta=api('jobs',view='updates',known={a:desk.states[a]['rev']})
            assert [j['id'] for j in delta['jobs']]==[b]
            api('archive_tasks',before=summary['before'])
            assert set(desk.states)=={b}
            assert api('task_detail',id=a)['state']['finished']
            api('cancel',id=b)
            with patch.object(engine,'command_path',return_value=''):
                failed=queue()
                assert desk.states[failed]['status']=='失败'
                rev=desk.states[failed]['rev']
                assert not api('discard_failed',confirmed=True,versions={failed:rev-1})['count']
                assert api('discard_failed',confirmed=True,versions={failed:rev})['count']==1
                assert failed not in desk.states
        assert not api('auto_approve')['enabled']
        assert api('auto_approve',enabled=True)['enabled']
        hub.close()
        desk=Desk(root/'desk')
        hub=Hub(desk)
        assert set(desk.states)=={b}
        assert {j['id'] for j in api('archived_tasks',query='测试')['rows']}=={a,failed}
        api('restore_task',id=a)
        assert set(desk.states)=={a,b} and api('archived_tasks')['rows'][0]['id']==failed
        assert api('auto_approve')['enabled']
        with patch.object(hub.pool,'submit',side_effect=lambda f,*a:f(*a)), \
                patch.object(engine,'command_path',return_value='codex.exe'), \
                patch('orchestra.runtime.turn',side_effect=[('{"tool":"request_approval","args":{"message":"方案"}}','abc','模拟'),
                    ('{"tool":"remember","args":{"scope":"work","message":"测试记忆"}}','abc','模拟'),
                    ('{"result":"结束"}','abc','模拟')]) as mocked:
            done=desk.states[queue()]
            assert done['status']=='已完成' and mocked.call_count==3,done
            assert not api('auto_approve',enabled=False)['enabled']
            mocked.side_effect=[('{"tool":"remember","args":{"scope":"work","message":"手动审批"}}','abc','模拟')]
            assert '工作记忆' in desk.states[queue()]['approval']['title']
    finally:
        hub.close()


if __name__=='__main__':
    root=Path(tempstore.mkdtemp('misc',prefix='orchestra-p25-'))
    try:
        check_tools(root)
        check_bound_cli(root)
        check_cli_compaction(root)
        check_tasks(root)
        print('Orchestra P21–25 OK')
    finally:
        shutil.rmtree(root)
