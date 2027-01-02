"""临时工作区与真实浏览器：逐次审批、渲染、交互断言、资源隔离及验收失效。"""
from copy import deepcopy
from _orchestra_approvals_check import allow, setup_org, Path, tempstore, shutil, patch, reply, wait, begin
from orchestra import acceptance, areas, browser_check, capabilities, delivery_state, tool_registry, toolsets, verifier, workspace, work_progress, work_state


def denied(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('没有拒绝无效操作')


def run(hub, graph, project):
    graph['rooms'][1].update(level=3, tool_plan='dev')
    graph['areas'] = [dict(id='docs', name='网页', color='jade', x=-280, y=0, w=720, h=200, folders=[str(project)])]
    graph = hub.request(dict(op='save_board', board=graph))
    room = areas.effective(graph, graph['rooms'][1])
    hub.auto_approve = False
    name = 'browser_test'
    entry, script = project/'index.html', project/'main.js'
    entry.write_text('<!doctype html><meta charset="utf-8"><button id="toggle">白昼</button><script src="main.js"></script>', encoding='utf8')
    script.write_text('toggle.onclick=()=>toggle.textContent="夜晚"', encoding='utf8')
    steps = [dict(action='click', selector='#toggle'), dict(action='assert_text', selector='#toggle', text='夜晚')]
    args = dict(path='index.html', files=['index.html', 'main.js'], steps=steps)
    tools = workspace.tools(room, False)
    assert name in tools and name in toolsets.select(room, tools) and capabilities.risk(name, args)=='critical'
    assert name not in toolsets.select(dict(room, tool_plan='files'), tools)
    assert name not in workspace.tools(dict(room, level=2), False)
    assert name not in workspace.tools(dict(room, level=5, mounts=[]), False)
    for text in ['不要运行网页自检','浏览器验收方案是什么','解释如何用浏览器测试','我用浏览器实测过了']:
        assert not verifier.extract_requirements(text)['required_ops']
    assert verifier.extract_requirements('请用 Edge 打开 D1/index.html')['required_ops']==[name]
    assert not verifier.extract_requirements('我用浏览器打开 D1/index.html，首帧卡死')['required_ops']
    assert not list(acceptance.read_targets('请用浏览器打开 D1/index.html'))
    assert not list(acceptance.read_targets(r'请用浏览器打开 D1\index.html'))
    assert not verifier.successful(name, '退出码 0')
    fake = dict(id='fake')
    verifier.declare(fake, '已用浏览器实测', dict(claims=['browser_test']))
    assert verifier.detect_fabrication(fake, '已用浏览器实测', dict(succeeded_tools=['run_test']))
    for bad in (dict(program='node'), dict(steps=[dict(action='eval', selector='body')]),
                dict(steps=[dict(action='click', selector='body', code='1')]), dict(files=[])):
        denied(tool_registry.normalize, dict(tool=name,args=dict(args,**bad)), tools)
    denied(browser_check._inputs, room, dict(args, path='file:///a.html'))
    for filename in ['../outside.js', str(script), 'ai_config.json', 'other.py', '.env']:
        denied(browser_check._inputs, dict(room, level=5), dict(args, files=[entry.name,filename]))
    with patch('orchestra.runtime.turn', return_value=reply(tool=name, args=args)), patch('orchestra.project_tools.run') as runner:
        tid = begin(hub, graph, '请用浏览器验收 D1/index.html')
        pending = wait(hub,tid,'等待授权')
        assert 'main.js' in pending['approval']['detail'] and not pending['approval'].get('scope')
        hub.request(dict(op='approve', id=tid, approval=pending['approval']['id'], accept=False))
        assert not runner.called
    with patch('orchestra.runtime.turn', side_effect=[reply(tool=name, args=args), reply(result='已用浏览器实测，点击切换按钮后显示夜晚。', claims=['browser_test','browser_interaction'])]):
        tid = begin(hub, graph, '请用浏览器交互验收 D1/index.html')
        pending = wait(hub,tid,'等待授权')
        script.write_text(script.read_text(encoding='utf8')+';', encoding='utf8')
        allow(hub,pending)
        changed = wait(hub,tid,'等待授权')
        assert pending['approval']['detail'] != changed['approval']['detail']
        allow(hub,changed)
        tree = wait(hub,tid,'已完成')
    report = tree['completion_report']
    assert report['evidence_level']=='browser_interaction' and report['browser']['assertions']==1,report
    node = tree['nodes'][0]
    ledger = verifier.build_ledger(tree, hub.main.tasks, {r['id']:r for r in graph['rooms']})
    assert {'browser_test','run_test'} <= set(ledger['succeeded_tools'])
    def review(t, data=ledger):
        return verifier.verify_completion(t, t['nodes'][0], '已用浏览器实测', data, graph)
    wrong = deepcopy(tree)
    wrong['nodes'][0]['message']='请用浏览器交互验收 D1/other.html'
    assert not review(wrong)['ok']
    changed_epoch = dict(tree, write_epoch=tree.get('write_epoch', 0) + 1)
    assert review(changed_epoch)['ok'], '隔离输入逐项核验通过时，无关写入不使网页凭证失效'
    assert acceptance.check_runs(ledger['tool_calls'], changed_epoch)[1], '不带完整依赖校验仍须保守失效'
    def audit(t, g=graph):
        return acceptance.check_runs(verifier.build_ledger(t)['tool_calls'], t, graph=g)
    assert audit(changed_epoch) == ([], False, True)
    assert '通过' in delivery_state.stage_report(changed_epoch, node, graph=graph)
    assert '不重复验证' in work_progress.resume_check(changed_epoch, dict(node, resume_from='暂停'), graph)
    revoked = deepcopy(graph)
    revoked['rooms'][1]['tool_plan'] = 'files'
    assert audit(tree, revoked) == ([], True, False)
    # 后发的同项复测可以跨员工接替；重叠执行、其他环境不能消掉失败。
    import json
    saved = json.loads(json.dumps(changed_epoch))
    passed = next(r for r in saved['nodes'][0]['evidence'] if r[0] == name)
    assert passed[1]['_retest'][2] == saved['test_sequence']
    old = deepcopy(passed)
    old[2:] = ['退出码 1', False]
    saved['nodes'].append(dict(id='earlier', target=node['target'], evidence=[old]))
    saved['test_sequence'] += 1
    passed[1]['_retest'][2] += 1
    assert audit(saved)[0]
    passed[1]['_retest'][1] = old[1]['_retest'][2]
    assert audit(saved) == ([], False, True)
    old[1]['_retest'][0] = 'other'
    assert audit(saved)[0]
    # 第二个真实隔离用例只依赖自己的入口。改变主脚本不能让另一个用例重测。
    solo = project/'solo.html'
    solo.write_text('<!doctype html><b>Ready</b>', encoding='utf8')
    solo_args = dict(path=solo.name, files=[solo.name])
    second = workspace.execute(room, name, solo_args, lambda *a, **kw: kw.get('readonly') is True)
    mixed = deepcopy(changed_epoch)
    work_state.receipt(mixed['nodes'][0], dict(tool=name, args=solo_args), second, write_epoch=0)
    assert audit(mixed) == ([], False, True)
    script.write_text('toggle.onclick=()=>{}', encoding='utf8')
    report = review(mixed, verifier.build_ledger(mixed))
    assert not report['ok'] and report['browser']['cases'] == 1 and audit(mixed) == ([], True, True)
    assert report['retest'] == {'expired': ['browser_test · ' + acceptance.browser_case(args)[:8]]}, report
    assert '过期' in delivery_state.stage_report(tree, node, graph=graph)
    assert '过期' in work_progress.resume_check(tree, dict(node, resume_from='暂停'), graph)
    solo.unlink()
    assert audit(mixed) == ([], True, False)
    print('跨写版本保留无关用例、不同环境和并发保护、撤权及删除、阶段与续办判断一致 OK')
    assert review(tree)['evidence_level']=='stale'
    assert review(changed_epoch)['evidence_level']=='stale'
    print('真实调度、审批前变更重审、拒绝零执行、断言成功、目标匹配和依赖失效 OK')
    def check(data):
        result = workspace.execute(room, name, data, lambda *a, **opts: opts.get('readonly') is True)
        assert bool(result.metadata['returncode']) != verifier.successful(name, result)
        return result
    failed = check(args)
    assert failed.metadata['returncode'] and '不符合预期' in failed, failed
    work_state.receipt(node, dict(tool=name,args=args), failed,write_epoch=0)
    assert review(tree, verifier.build_ledger(tree, None, {}))['evidence_level']=='failed'
    frame = check(dict(args, steps=[], viewport='mobile'))
    assert not frame.metadata['returncode'],frame
    temp = deepcopy(tree)
    temp['nodes'][0]['evidence']=[]
    work_state.receipt(temp['nodes'][0],dict(tool=name,args=dict(args,steps=[],viewport='mobile')),frame,write_epoch=0)
    assert not review(temp, verifier.build_ledger(temp,None,{}))['ok']
    # 先前就已满足的条件不能证明按钮生效。
    no_change = dict(args,steps=[steps[0],dict(steps[1], text='白昼')])
    unchanged = check(no_change)
    assert unchanged.metadata['returncode']==0 and not unchanged.browser_receipt['checks'][0]['changed']
    work_state.receipt(temp['nodes'][0],dict(tool=name,args=no_change),unchanged,write_epoch=0)
    assert not review(temp, verifier.build_ledger(temp,None,{}))['ok']
    failed = check(dict(args, files=['index.html'], steps=[]))
    assert failed.metadata['returncode'] and 'main.js' in failed,failed
    print('点击无效果、仅首帧不能冒充交互、漏列本地依赖被阻止 OK')
    for source, expect, steps in [('<canvas></canvas>', '画布', [dict(action='assert_canvas', selector='canvas')]),
                                  ('<b>ok</b><script>throw Error("首帧异常")</script>', '首帧异常', []),
                                  ('<b>ok</b><script>while(true){}</script>', 'Timeout', []),
                                  ('<b>ok</b><img src="https://example.invalid/x.png">', '错误', [])]:
        entry.write_text('<!doctype html><meta charset="utf-8">'+source,encoding='utf8')
        failed=check(dict(path=entry.name, files=[entry.name], steps=steps))
        assert failed.metadata['returncode'] and expect in failed,failed
    print('空白画布、首帧异常、渲染卡死、外部资源拦截 OK')


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-web-check-')).resolve()
    hub, graph = setup_org(root)
    try:
        project = root/'project'
        project.mkdir()
        run(hub, graph, project)
    finally:
        hub.close()
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra 受控网页自检 OK')
