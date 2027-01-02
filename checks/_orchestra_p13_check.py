"""Orchestra P13 离线检查：任务要求提取、台账核对、自动补办、虚假完成拦截、部分完成与复杂复核。"""
import json
import shutil
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import verifier


def tool(_name, **args):
    return dict(tool=_name, args=args)


def wait_task(hub, ident):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        j = next(r for r in hub.request(dict(op="jobs")) if r["id"] == ident)
        if j["done"]:
            return j
        time.sleep(0.02)
    raise AssertionError("等待任务超时")


def setup_hub(root, two_workers=True):
    hub = Hub(Desk(root / "Orchestra"))
    g = hub.request(dict(op="board"))["board"]
    g["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
    g["rounds"] = 20
    g["rooms"][1].update(name="主管", profile="mock", delegate=True, policy="silent")
    g["rooms"][2].update(name="员工甲", profile="mock", policy="silent")
    if two_workers:
        g["rooms"].append(dict(g["rooms"][2], id="three", name="员工乙", x=320, y=180))
        g["edges"] = [["main", "one"], ["one", "two"], ["one", "three"]]
        g["relations"] = [
            dict(source="one", target="two", actions=["send", "delegate"]),
            dict(source="one", target="three", actions=["send", "delegate"]),
        ]
    else:
        g["edges"] = [["main", "one"], ["one", "two"]]
        g["relations"] = [dict(source="one", target="two", actions=["send", "delegate"])]
    g = hub.request(dict(op="save_board", board=g))
    return hub, g


def check_requirements_rules():
    for text in ('读取 run_test.py', '检查 test_run_test_impl 的实现', '执行 run_tests.py'):
        assert 'run_test' not in verifier.extract_requirements(text)['required_ops'], text
    for text in ('务必使用 `run_test`', '请调用run_test。', 'run_test(name)'):
        assert 'run_test' in verifier.extract_requirements(text)['required_ops'], text
    r1 = verifier.extract_requirements("让两个员工分别生成一个随机数", "", ["员工甲", "员工乙"])
    assert r1["min_workers"] == 2 and r1["distinct_workers"] and not r1["needs_model_check"], r1
    r2 = verifier.extract_requirements("让员工甲和员工乙分别写一首诗并写入文件", "必须包含押韵评价与逻辑一致性分析", ["员工甲", "员工乙"])
    assert r2["min_workers"] == 2 and "write_file" in r2["required_ops"]
    assert set(r2["required_targets"]) == {"员工甲", "员工乙"} and r2["needs_model_check"], r2
    group = verifier.extract_requirements('算法和页面分别开发，三人都限本目录这三个文件', '', ['算法','页面'])
    for count in (2, 3):
        verifier.enrich_requirements(group, {'min_workers':count}, ['算法','页面'])
        assert group['min_workers'] == 2, group
    assert verifier.extract_requirements('含主管共三人分别执行')['min_workers'] == 2
    assert verifier.extract_requirements('委派三人都限本目录')['min_workers'] == 3
    assert verifier.extract_requirements('至少六名员工')['min_workers'] == 6
    assert verifier.extract_requirements('示例：至少六名员工')['min_workers'] == 0
    assert verifier.extract_requirements('三人都限本目录，另委派三名员工')['min_workers'] == 3
    negative = verifier.extract_requirements('请不要运行测试，也不要写入 out.txt')
    verifier.enrich_requirements(negative, {'required_ops':['run_test','write_file']}, [])
    assert not negative['required_ops']
    names = ['设计','开发','审查']
    for text in ('比较设计与开发的差异', '设计和开发分别有什么区别？', '可委派设计和开发分别完成',
                 '按需安排两名员工', '自行决定是否委派三名员工', '如需委派两名员工', '可以指派两名员工'):
        soft = verifier.extract_requirements(text, connected_names=names)
        assert not soft['min_workers'] and not soft['required_targets'] and not soft['excluded_targets'], soft
    assert not verifier.extract_requirements('评估修改文件的风险')['required_ops']
    assert verifier.extract_requirements('不要委派设计', connected_names=names)['excluded_targets'] == ['设计']
    assert verifier.extract_requirements('交给开发分析库存', connected_names=names)['required_targets'] == ['开发']
    assert verifier.extract_requirements('让多名员工分别核对', connected_names=names)['min_workers'] == 2
    assert set(verifier.extract_requirements('让所有员工分别核对', connected_names=names)['required_targets']) == set(names)
    node = dict(message='汇总资料', instructions=[dict(message='视情况运行测试'), dict(message='可让两名员工分别核对')])
    eff = verifier.effective_requirements({}, node)['reqs']
    assert not eff['required_ops'] and not eff['min_workers']
    node['instructions'].append(dict(message='必须运行测试'))
    assert verifier.effective_requirements({}, node)['reqs']['required_ops'] == ['run_test']
    for text in ('分析三人称叙事','请介绍 two agents 的区别'):
        assert not verifier.extract_requirements(text)['min_workers']
    assert verifier.extract_requirements('不要写入文件，但要运行测试')['required_ops']==['run_test']
    print("P13: requirement extraction rules OK")


def check_migration():
    graph = dict(rooms=[dict(id='a', name='员工甲'), dict(id='b', name='员工乙')],
                 edges=[['lead', 'a'], ['lead', 'b']])
    root = dict(id='root', target='lead', message='请安排六名员工分别处理，写入文件并运行测试。',
                work_decisions=['主题 → 蓝色'], instructions=[dict(id='1', source='main', message='取消人数要求，不用运行测试'),
                                                           dict(id='2', source='a', message='委派三人')])
    old = dict(source='rules', min_workers=6, required_ops=['write_file', 'run_test'], version='v0:old')
    tree = dict(nodes=[root], requirements=old, required_rooms=['a'], write_epoch=7, approval={'id': 'unchanged'},
                work_plan={'revision': 3}, cost_est=1.25, independent_review=True)
    before = json.dumps(tree, ensure_ascii=False)
    assert verifier.effective_requirements(tree, root)['reqs']['min_workers'] == 0
    assert json.dumps(tree, ensure_ascii=False) == before
    # 在构造新投影期间失败，原快照没有半更新；成功后不重复迁移、不改授权、计量和已交付状态。
    with patch.object(verifier, 'extract_requirements', side_effect=RuntimeError('中断')):
        try:
            verifier.sync_requirements(tree, root, graph)
        except RuntimeError:
            assert json.dumps(tree, ensure_ascii=False) == before
        else:
            raise AssertionError('旧规则必须重新提取')
    first = verifier.sync_requirements(tree, root, graph)
    req = first['reqs']
    assert req['required_ops'] == ['write_file'] and req['required_rooms'] == ['a']
    assert req['min_workers'] == 0 and first['require_independent']
    assert first['version'] != old['version'] and req['rules_version'] == verifier.REQUIREMENT_RULES_VERSION
    assert json.dumps(dict(tree, requirements=old), ensure_ascii=False) == before
    snapshot = json.dumps(tree, sort_keys=True)
    restored = json.loads(snapshot)
    with patch.object(verifier, 'extract_requirements', side_effect=AssertionError('不重复解析旧任务书')):
        for _ in range(100):
            assert verifier.sync_requirements(restored, restored['nodes'][0], graph) == first
    assert json.dumps(restored, sort_keys=True) == snapshot
    future = dict(schema_version=verifier.REQUIREMENT_SCHEMA_VERSION + 1, min_workers=6)
    newer = dict(requirements=future)
    try:
        verifier.sync_requirements(newer, root, graph)
    except ValueError:
        assert newer['requirements'] is future
    else:
        raise AssertionError('不得覆盖未来格式的约束')
    with patch.object(verifier, 'REQUIREMENT_RULES_VERSION', verifier.REQUIREMENT_RULES_VERSION + 1):
        revised = verifier.effective_requirements(tree, root)
        assert revised['version'] != first['version'] and revised['reqs']['min_workers'] == 0
    root['instructions'][0]['message'] = '改为两名员工，仍须运行测试'
    changed = verifier.sync_requirements(tree, root, graph)
    assert changed['version'] != first['version'] and changed['reqs']['min_workers'] == 2
    assert 'run_test' in changed['reqs']['required_ops']
    root['work_decisions'].append('负责人 → 主管')
    assert verifier.sync_requirements(tree, root, graph)['version'] != changed['version']
    # 旧数据缺少来源时不自动放宽。普通的业务数字、禁止测试或用户的反向否定都不是撤销人数。
    for text in ('员工不要运行测试', '不要安排测试', '不要取消人数要求', '改为支持三人游戏'):
        legacy = dict(requirements=dict(min_workers=6))
        node = dict(message='整理文档', instructions=[dict(message=text)])
        assert verifier.sync_requirements(legacy, node)['reqs']['min_workers'] == 6, text
        node['instructions'].append(dict(message='撤销六人限制'))
        assert verifier.sync_requirements(legacy, node)['reqs']['min_workers'] == 0
    # 明确点名不因员工临时不可用而丢失；模型只保留校验通过的增量，不可重建用户已撤销操作。
    node = dict(message='由员工甲与员工乙分别完成', target='lead')
    model = verifier.extract_requirements(node['message'], connected_names=['员工甲','员工乙'])
    verifier.enrich_requirements(model, dict(required_ops=['run_test','fake']), [])
    tree = dict(requirements=dict(model, model_requirements=dict(required_ops=['run_test'], min_workers=3,
                                                               required_targets=['员工丙'])))
    first = verifier.sync_requirements(tree, node, graph)
    assert first['reqs']['min_workers'] == 2 and '员工丙' not in first['reqs']['required_targets']
    assert first['reqs']['suggested_ops'] == ['run_test'] and not first['reqs']['required_ops']
    assert first == verifier.effective_requirements(tree, node)
    node['instructions'] = [dict(message='不用运行测试')]
    result = verifier.sync_requirements(tree, node, dict(rooms=[], edges=[]))['reqs']
    assert set(result['required_targets']) == {'员工甲','员工乙'} and not result['required_ops']
    verifier.enrich_requirements(result, dict(required_ops=['run_test']), [])
    assert not result['required_ops']
    node['instructions'].append(dict(message='禁止委派'))
    result = verifier.sync_requirements(tree, node, graph)['reqs']
    verifier.enrich_requirements(result, dict(min_workers=6, required_targets=['员工甲']), ['员工甲'])
    assert not result['required_targets'] and result['min_workers'] == 0
    print('P66 来源、指令覆盖、版本迁移与 100 次快照幂等 OK')


def check_unavailable(root):
    from orchestra import tasks, runtime
    hub, g = setup_hub(root)
    try:
        req = dict(op='queue', source='main', target='one', message='总结方案',
                   criterion='必须包含性能说明及风险分析', revision=g['revision'])
        answers = [('{"result":"已总结"}','','mock'), ('invalid','','mock')]
        with patch('orchestra.runtime.turn',side_effect=answers) as model:
            state=wait_task(hub,hub.request(req)['id'])
        assert model.call_count==2 and state['partial'] and '尚未核验' in state['missing_items'][0],state
        source = tasks.create(req,g,'v')
        tree = tasks.branch(source,g,'v',message='让员工甲与员工乙分别工作')
        assert tree['requirements']['needs_model_check'] and tree['requirements']['min_workers']==2
        job = runtime.Job(hub.main,req,g,tree=tree)
        first=tree['nodes'][0]
        job.record(first,tool('write_file',path='a.md',content='\n'*50000),'已写入 a.md')
        for rid, st in [('two','已完成'),('three','失败')]:
            tree['nodes'].append(dict(tasks.node('one',rid,'工作',parent=first['id']),state=st))
        ledger = verifier.build_ledger(tree)
        assert 'write_file' in ledger['succeeded_tools']
        verifier.declare(first, '已安排两位员工，但只有一位已交付', dict(dispatched=2))
        assert not verifier.detect_fabrication(first,'已安排两位员工，但只有一位已交付',ledger,is_root=True)
        print('P13: invalid verdict, branch requirements & long evidence OK')
    finally:
        hub.close()


def check_47_auto_repair(root):
    """复现「两个员工分别生成随机数却只派 1 人返回 47」：应拦截并自动补办第二人。"""
    hub, g = setup_hub(root / "repair", two_workers=True)
    pm_prompts = []
    try:
        def scripted(chat, msg, folder, ctx):
            name = chat["room_name"]
            if name == "主管":
                pm_prompts.append(msg)
                n = len(pm_prompts)
                if n == 1:
                    # 故意只用一次 send_message 发给员工甲
                    return json.dumps(tool("send_message", target="员工甲", message="请生成一个随机数")), "s", "mock"
                if n == 2:
                    # 收到 47 后故意漏派员工乙，试图直接返回 47
                    assert "47" in msg
                    return json.dumps(dict(result="47")), "s", "mock"
                if n == 3:
                    # 收到 P13 完工检验自动补办提示后补派员工乙
                    assert "完工前校验未通过" in msg and "员工乙" in msg, msg
                    assert not chat['history'] and not chat.get('sid'), '未验收的草稿不应进入上下文或续接会话'
                    return json.dumps(tool("send_message", target="员工乙", message="请生成一个随机数")), "s", "mock"
                assert "83" in msg
                return json.dumps(dict(result="员工甲：47；员工乙：83")), "s", "mock"
            if name == "员工甲":
                return json.dumps(dict(result="47")), "s", "mock"
            if name == "员工乙":
                return json.dumps(dict(result="83")), "s", "mock"
            raise AssertionError(name)

        with patch("orchestra.runtime.turn", side_effect=scripted):
            tid = hub.request(dict(op="queue", source="main", target="one",
                                   message="让两个员工分别生成一个随机数", revision=g["revision"]))["id"]
            j = wait_task(hub, tid)
            assert j["status"] == "已完成" and not j["partial"], j
            assert "47" in j["result"] and "83" in j["result"]
            detail = hub.request(dict(op="task_detail", id=tid))
            assert detail["completion_report"]["ok"]
            rows = hub.request(dict(op='history', source='main', target='one', revision=g['revision']))
            assert len(rows) == 1 and rows[0]['result'] == j['result'], rows
            assert any(e["kind"] == "verify_repair" for e in detail["timeline"])
        print("P13: '47' incomplete dispatch caught & auto-repaired OK")
    finally:
        hub.close()


def check_partial_completion(root):
    """仅连接 1 个员工房间时要求 2 人分别执行，应落为「部分完成」而非「已完成」。"""
    hub, g = setup_hub(root / "partial", two_workers=False)
    pm_turns = 0
    try:
        def scripted(chat, msg, folder, ctx):
            nonlocal pm_turns
            if chat["room_name"] == "主管":
                pm_turns += 1
                if pm_turns == 1:
                    return json.dumps(tool("send_message", target="员工甲", message="生成一个随机数")), "s", "mock"
                return json.dumps(dict(result="员工甲生成了 47，但没有第二名员工可用")), "s", "mock"
            return json.dumps(dict(result="47")), "s", "mock"

        with patch("orchestra.runtime.turn", side_effect=scripted):
            tid = hub.request(dict(op="queue", source="main", target="one",
                                   message="让两个员工分别生成一个随机数", revision=g["revision"]))["id"]
            j = wait_task(hub, tid)
            assert j["status"] == "部分完成" and j["partial"] and j["finished"], j
            assert j["completion_report"]["missing_items"]
            assert "47" in j["result"] and "未完成" in j["result"]
            desk = hub.desk('default')
            rows = [row for path in desk.folder.glob('?' * 24 + '.json') for row in desk.load(path.stem)['history']
                    if row.get('task_id') == tid and row.get('target') == 'one']
            assert len(rows) == 1 and rows[-1]['status'] == '部分完成' and (rows[-1]['answer'] or rows[-1]['result']) == j['result']
            mails = hub.request(dict(op="inbox"))
            assert not any(m["kind"] == "部分完成" for m in mails), mails
            ov = hub.request(dict(op="metrics"))["overview"]
            assert ov["tasks_partial"] == 1 and ov["tasks_completed"] == 0, ov
            inherited = {}
            def follow(chat, *args):
                inherited.update(chat)
                return '{"result":"已核对"}', 'new', 'mock'
            with patch('orchestra.runtime.turn', side_effect=follow):
                later = hub.request(dict(op='queue', source='main', target='one', message='上次还缺什么', revision=g['revision']))
                assert wait_task(hub, later['id'])['status'] == '已完成'
                assert not inherited.get('sid') and inherited['history'][-1]['result'] == j['result'], inherited['history']
        print("P13: partial completion state & metrics OK")
    finally:
        hub.close()


def check_fabrication_and_complex_verify(root):
    """虚假声称写文件必须拦截；复杂 criterion 才调用模型终审。"""
    hub, g = setup_hub(root / "fab", two_workers=True)
    ws_dir = root / "ws"
    ws_dir.mkdir(parents=True, exist_ok=True)
    g["areas"] = [dict(id="a1", name="工作区", color="jade", x=-300, y=0, w=800, h=400, folders=[str(ws_dir)])]
    g["rooms"][1].update(level=2, deny_files=False, agent=True)
    g = hub.request(dict(op="save_board", board=g))
    pm_prompts = []
    try:
        def fab_script(chat, msg, folder, ctx):
            if chat["room_name"] == "主管":
                assert '你是任务要求提取器' not in msg
                pm_prompts.append(msg)
                n = len(pm_prompts)
                if n == 1:
                    # 未调用 write_file 却宣称已写入文件
                    return json.dumps(dict(result="已写入 out.txt，任务全部完成", claims=["write_file"])), "s", "mock"
                if n == 2:
                    assert "虚假完成拦截" in msg and "完工前校验未通过" in msg, msg
                    return json.dumps(tool("write_file", folder="D1", path="out.txt", content="ok")), "s", "mock"
                if n == 3:
                    return json.dumps(dict(result="已实际写入 out.txt", claims=["write_file"])), "s", "mock"
                if n == 4:
                    # 复杂语义终审第 1 次驳回
                    assert "你是任务完工验收器" in msg, msg
                    return json.dumps(dict(reply=json.dumps({"pass": False, "missing": ["缺少性能说明"]}))), "s", "mock"
                if n == 5:
                    assert "缺少性能说明" in msg, msg
                    return json.dumps(dict(result="已实际写入 out.txt，附带性能说明：O(1)")), "s", "mock"
                assert "你是任务完工验收器" in msg
                return json.dumps(dict(reply=json.dumps({"pass": True, "missing": []}))), "s", "mock"
            raise AssertionError(chat["room_name"])

        with patch("orchestra.runtime.turn", side_effect=fab_script):
            tid = hub.request(dict(
                op="queue", source="main", target="one",
                message="把结果写入文件 out.txt",
                criterion="输出须包含对实现方案的性能说明与边界条件分析",
                revision=g["revision"],
            ))["id"]
            end = time.monotonic() + 8
            approved = False
            while time.monotonic() < end:
                j = next(r for r in hub.request(dict(op="jobs")) if r["id"] == tid)
                if j.get("approval") and not approved:
                    approved = True
                    hub.request(dict(op="approve", id=tid, approval=j["approval"]["id"], accept=True))
                if j["done"] and not j.get("approval"):
                    break
                time.sleep(0.02)
            assert j["status"] == "已完成" and (ws_dir / "out.txt").read_text("utf-8") == "ok", j
            info = hub.request(dict(op='task_detail', id=tid))
            assert info['requirements']['source'] == 'rules' and len(pm_prompts) == 6
        # 重复同一虚报时，由同一个终验缺口收敛，不先单独自纠两轮再触发补办。
        with patch('orchestra.runtime.turn', return_value=('{"result":"测试已通过","claims":["run_test"]}', '', 'mock')) as model:
            tid = hub.request(dict(op='queue', source='main', target='one', message='汇总资料', revision=g['revision']))['id']
            state = wait_task(hub, tid)
        assert state['partial'] and model.call_count == 2 and '无对应成功调用记录' in str(state['missing_items'])
        assert verifier.extract_requirements('Ask three employees to run tests')['min_workers'] == 3
        supervisor = {}
        verifier.declare(supervisor, '已分别安排两位员工', dict(dispatched=2))
        assert verifier.detect_fabrication(supervisor, '已分别安排两位员工', {}, is_root=True)
        failed = dict(id='one', target='one', steps=[json.dumps(['run_test', {}, '退出码 1\n退出码 0'])])
        ledger = verifier.build_ledger(dict(nodes=[failed]))
        verifier.declare(failed, '测试已通过', dict(claims=['run_test']))
        assert verifier.detect_fabrication(failed, '测试已通过', ledger)
        print("P13: fabrication guard & complex criterion model check OK")
    finally:
        hub.close()


if __name__ == "__main__":
    root = Path(tempstore.mkdtemp("misc", prefix="orchestra-p13-"))
    try:
        check_requirements_rules()
        check_migration()
        check_unavailable(root)
        check_47_auto_repair(root)
        check_partial_completion(root)
        check_fabrication_and_complex_verify(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("Orchestra P13 OK")
