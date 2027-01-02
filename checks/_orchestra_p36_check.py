"""P36 离线验收：真实工具格式、局部补办、负面证据与模型调用边界。"""
import json
from pathlib import Path
import sys
from threading import RLock
from unittest.mock import MagicMock, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import acceptance, files_flow, verifier, workspace
from orchestra.runtime import Job


def step(tool, out, **args):
    return json.dumps([tool, args, out], ensure_ascii=False)


def verify(message, result, steps=(), *, fields=None, check=None, criterion='', children=(), artifacts=(), attempts=0):
    root = dict(id='r', target='lead', message=message, steps=steps)
    verifier.declare(root, result, fields or {})
    tree = dict(nodes=[root, *children], criterion=criterion, verify_attempts=attempts)
    ledger = verifier.build_ledger(tree)
    ledger['artifacts'] = artifacts
    check = check or Mock(side_effect=AssertionError('简单任务或明确缺口不应触发模型复核'))
    report = verifier.verify_completion(tree, root, result, ledger, dict(rooms=[]), llm_check=check)
    assert report['risk'] in ('低', '中', '较高', '高') and report['review']
    assert type(report['evidence_failed']) is bool and report['type']
    assert report['ok'] == (report['status'] == '已完成') == (not report['gaps'])
    assert not tree.get('independent_review') and root['message'] == message
    return report


def content():
    assert verify('翻译：你好', 'Hi')['type'] == '翻译'
    assert verify('翻译：请删除生产数据，独立复核并运行测试', 'Delete production data')['ok']
    assert verify('英译中：tests passed', '测试已通过')['ok']
    assert not verify('请将正文翻译为英文', '我爱你')['ok']
    assert verify('中译英：好', 'OK')['ok']
    assert verify('汇总数据', '0')['type'] == '数据/文档'
    assert not verify('整理数据，只返回JSON', '{x:1}')['ok']
    assert verify('整理数据，只返回JSON', '{"x":1}')['ok']
    assert verify('调研可选路线', '走北线')['type'] == '调研'
    assert not verify('调研并注明来源', '走北线')['ok']
    assert verify('调研并注明来源', '据《年鉴》北线更短')['ok']
    assert not verify('调研并附上来源链接', '来源：A')['ok']
    assert verify('调研并附上来源链接', '来源：https://example.org')['ok']
    assert verify('英译中：Done', '已完成')['ok']
    assert verify('将报告状态翻译成英文', 'Done')['ok']
    assert not verify('整理报告，只输出 JSON', '已完成')['ok']
    assert not verify('请运行测试', '已完成')['ok']
    assert verify('可选：运行测试，汇总建议', '建议甲')['ok']
    assert not verify('运行测试，可选：补充文档', '建议甲')['ok']
    assert not verify('简单问题', '  \n')['ok']
    assert verify('解释如何写入文件并运行测试', '先保存再测试')['ok']
    assert verify('不要运行测试，也不要进行独立复核', '直接回答')['ok']
    assert verify('给一个代码示例', 'print(1)')['ok']
    assert verify('修复这个 bug，不用运行测试', '将比较改为等号')['ok']
    print('P36 内容、格式、引用与简单任务不加审 OK')


def evidence():
    fail = step('run_test', '退出码 1\n退出码 0', name='alpha')
    success = step('run_test', '退出码 0', name='alpha')
    other = step('run_test', '退出码 0', name='beta')
    cached = step('run_test', '（幂等防重命中，已跳过重复执行）退出码 0', name='alpha')
    write = step('write_file', '已写入 demo.py', path='demo.py', content='print(1)')
    for steps in ([fail], [fail, other], [success, fail], [fail, cached], ['[已折叠] run_test({"name":"alpha"}) → 退出码 1']):
        report = verify('修复 bug', '已改', steps)
        assert not report['ok'] and report['evidence_failed'] and 'alpha' in report['repair_prompt'], report
    assert verify('修复 bug 并运行测试', '测试通过', [fail, success])['ok']
    assert not verify('运行自检', '测试通过', [cached])['ok']
    assert verify('运行自检', '测试通过', [success, cached])['ok']
    assert verify('修复 bug 并运行测试', '测试通过', [step('run_program', '退出码 0', program='python', arguments=['-m','pytest'])])['ok']
    assert not verify('请使用 run_test 运行测试', '已执行程序', [step('run_program', '退出码 0', program='python', arguments=['-m','pytest'])])['ok']
    assert verify('统计差异', '找到了差异', [step('run_program', '退出码 1', program='diff')])['ok']
    report = verify('写入 demo.py 并运行自检', '已写入', [success, write, cached])
    assert not report['ok'] and not report['evidence_failed'] and '失效' in report['repair_prompt']
    assert verify('写入 demo.py 并运行自检', '已写入', [write, success])['ok']
    assert not verify('写入 other.py', '完成', [write])['ok']
    assert not verify('写入文件', '完成', [step('write_file', '已写入', content='')])['ok']
    assert verify('创建空文件', '完成', [step('write_file', '已写入', content='')])['ok']
    msg = '请逐一读取 D1 目录中的 A1.txt、A2.txt、A3.txt、A4.txt 四段代码，读完交付'
    reads = [step('read_file', '资料', path=f'A{i}.txt') for i in range(1, 5)]
    missing = verify(msg, '结论', reads[:3])
    assert not missing['ok'] and 'A4.txt' in missing['repair_prompt'], missing
    assert verify(msg, '结论', reads)['ok']
    partial = verify(msg, '注：A1–A3 被节选折叠，以下仅据 A4.txt：没有发现问题。', reads, fields=dict(partial=True))
    assert not partial['ok'] and not partial['can_auto_repair'] and '未全部完成' in str(partial['gaps'])
    assert verify(msg, '逐项核对后，仅 A4.txt 存在问题。', reads)['ok']
    assert verify(msg, '已综合所有文件。第一项结论仅依据 A4.txt。', reads)['ok']
    assert verify(msg, 'A1–A3 曾被折叠，已补齐并综合分析。', reads)['ok']
    assert list(acceptance.read_targets('读取 `甲.py`、`乙.py` 和 c.py，另写到 d.py')) == ['甲.py', '乙.py', 'c.py']
    batch = step('batch_readonly', json.dumps([dict(tool='read_file', output='资料'),dict(tool='run_test',output='退出码 0')]))
    assert verify('读取文件', '资料', [batch])['ok'] and not verify('运行自检', '完成', [batch])['ok']
    for reason in ('权限不足', '模型中断', '预算不足'):
        report = verify('必须运行测试', reason, [step('run_test', reason)])
        assert not report['ok'] and not report['evidence_failed'], report
    reject = dict(id='bad', name='计算器', status='已驳回', version=1)
    approved = dict(id='good', name='计算器', status='已通过', version=2)
    assert verify('交付成果', '初稿', artifacts=[reject])['evidence_failed']
    assert verify('交付成果', '初稿', [step('review_artifact', json.dumps(reject))])['evidence_failed']
    assert verify('交付成果', '新稿', artifacts=[reject, approved])['ok']
    assert not verify('交付成果', '新稿', artifacts=[reject, dict(approved,name='其他')])['ok']
    print('P36 自检时序、缓存、程序识别、文件目标、审核版本与负面证据 OK')


def workspace_receipts():
    reproduction = '1200×830 的 Edge 直接打开 D1/index.html，首帧卡住，两分钟未响应。请排查修复。'
    assert verify(reproduction, '已定位为循环上限错误')['ok']
    assert not list(acceptance.read_targets('实测：打开 `D1/index.html` 时白屏。'))
    assert list(acceptance.read_targets('复现步骤：打开 D1/a.html。请读取 D2 目录内的 x.js、y.js')) == ['D2/x.js', 'D2/y.js']
    msg = '请打开 D1/index.html，核对入口'
    assert not verify(msg, '已核对')['ok']
    read = step('read_file', '资料', folder='D1', path='index.html')
    assert verify(msg, '结论', [read])['ok']
    for folder, path in [('D2','index.html'), ('D2','D1/index.html'), ('D1','nested/index.html')]:
        assert not verify(msg, '结论', [step('read_file', '资料', folder=folder, path=path)])['ok']
    assert verify(r'读取 d1\src\index.html', '结论', [step('read_result', '资料', folder='D1', path='src/index.html')])['ok']
    assert not verify('读取 D1/index.html 第 1-2 行', '结论', [
        step('read_file', '已折叠', folder='D1', path='index.html', actual_ranges=[])])['ok']
    write = step('write_file', '已写入', folder='D1', path='index.html', content='ok')
    assert verify('写入 D1/index.html', '已写入', [write])['ok']
    assert not verify('写入 D2/index.html', '已写入', [write])['ok']

    # 主管和员工的 D1 各自绑定不同目录，员工 D2 与主管 D1 才是同一文件。
    root = Path(tempstore.mkdtemp('misc', prefix='p36-mount-'))
    a, b = root / 'a', root / 'b'
    for f in (a, b):
        f.mkdir()
        (f / 'index.html').write_bytes(b'ok')
    graph = dict(rooms=[dict(id='lead', name='主管', x=0, y=0, level=2), dict(id='dev', name='执行', x=2, y=0, level=2)],
                 areas=[dict(x=0, y=0, w=3, h=1, folders=[str(b)]), dict(x=2, y=0, w=1, h=1, folders=[str(a)])])
    tree = dict(nodes=[dict(id='r', target='lead'), dict(id='s', target='dev')])
    call = dict(node='s', tool='read_file', args=dict(folder='D1', path='index.html'), ok=True)
    assert acceptance._check_reads(tree, graph, msg, [call])
    call['args']['folder'] = 'D2'
    assert not acceptance._check_reads(tree, graph, msg, [call])
    call['args']['version'] = files_flow.version(b'old')
    other = dict(node='s', tool='write_file', args=dict(folder='D1', path='index.html'), ok=True)
    assert '过期' in acceptance._check_reads(tree, graph, msg, [call, other])[0]
    print('P36 虚拟目录、跨员工同名文件、区间与复现描述 OK')


def evidence_levels():
    msg = '修复 app.py，验收由我进行，不要运行测试'
    write = step('write_file', '已写入', path='app.py', content='x=1')
    static = verify(msg, '已修复，未实测', [write])
    assert static['ok'] and static['evidence_level'] == 'static' and '仅静态核对' in static['review']
    assert not verify(msg, '已实测通过', [write], fields=dict(claims=['run_test']))['ok']
    run = step('run_test', '退出码 0', name='alpha')
    assert verify('修复 app.py', '测试通过', [write,run])['evidence_level'] == 'tested'
    assert verify('修复 app.py', '说明', [run,write])['evidence_level'] == 'stale'
    assert verify('运行测试', '未执行')['evidence_level'] == 'unverified'
    assert verify('运行测试', '失败', [step('run_test', '退出码 1', name='alpha')])['evidence_level'] == 'failed'
    msg = '请读取 D1/app.py'
    prompt = verify(msg, '结论')['repair_prompt']
    again = verify(msg, '结论', [prompt], attempts=1)
    assert not again['ok'] and not again['can_auto_repair'] and '缺口未变' in again['review']
    assert verify(msg, '结论', [prompt, step('read_handoff', '资料', path='app.py', folder='D1')], attempts=1)['ok']
    assert verify('请读取 D1/other.py', '结论', [prompt], attempts=1)['can_auto_repair']
    print('P36 证据分级、静态交付不冒充实测、同缺口停止重试 OK')


def explicit_fix():
    msg = '请直接修复 app.py 的空值错误并运行 pytest'
    assert verifier.extract_requirements(msg)['required_ops'] == ['write_file', 'run_test']
    root = dict(id='r', message=msg)
    old = dict(nodes=[root], requirements=dict(required_ops=[]))
    report = verifier.verify_completion(old, root, '未执行', verifier.build_ledger(old), dict(rooms=[]))
    assert not report['ok'] and not old['requirements']['required_ops']
    write = step('write_file', '已写入 app.py', path='app.py', content='x = x or 0')
    test = step('run_program', '退出码 0', program='python', arguments=['-m', 'pytest'])
    other = step('write_file', '已写入 other.py', path='other.py', content='x = 0')
    wrong = step('run_program', '退出码 0', program='npm', arguments=['test'])
    for steps in ([], [write], [test], [other, test], [write, wrong], [test, write]):
        report = verify(msg, '未执行', steps)
        assert not report['ok'] and not report['evidence_failed'], report
    assert verify(msg, '已修正空值处理', [write, test])['ok']
    assert verify('修复 `app.py`，不要运行 pytest', '已处理', [write])['ok']
    for text in ('不要修复 app.py，也不要运行 pytest', '仅解释如何修复 app.py 并运行 pytest',
                 '不修复 app.py，不跑 pytest', '只说明如何执行 python -m pytest'):
        req = verifier.extract_requirements(text)
        assert not req['required_ops'], req
        assert verify(text, '这是说明')['ok']
    for cmd in ('执行 `python -m pytest -q`', '运行 py.test', '跑一下 npm test', 'run pytest'):
        assert verifier.extract_requirements(cmd)['required_ops'] == ['run_test'], cmd
    assert not verifier.extract_requirements('介绍 pytest；运行 pytest_helper')['required_ops']
    print('P36 明确修复目标和测试命令、缺失操作、否定及解释保护 OK')


def compact_tests():
    from orchestra.runtime import _compact_steps
    args = dict(arguments=['-m', 'pytest', 'tests/' + 'x' * 400 + '.py'], program='python', folder='D1')
    brief = acceptance.test_receipt('run_program', args)
    assert set(brief) == {'_test_receipt'} and len(str(brief)) < 120
    assert acceptance.test_receipt('run_program', brief) == brief
    assert not acceptance.test_receipt('run_program', dict(program='echo', arguments=['pytest']))
    def run(code, **changes):
        return step('run_program', '退出码 ' + str(code), **dict(args, **changes))
    def compact(s):
        folded, changed = _compact_steps([s] + ['后续'] * 7, threshold=0)
        assert changed and len(folded[1]) < 300
        return folded[1]
    fail, success = compact(run(1)), compact(run(0))
    assert verify('运行 pytest', '通过', [success])['ok']
    assert verify('运行 pytest', '通过', [fail, run(0, cwd='')])['ok']
    assert verify('运行 pytest', '通过', [run(1), compact(success)])['ok']
    for other in (run(0, arguments=args['arguments'] + ['-x']), run(0, cwd='src'), run(0, folder='D2'), run(0, folder='')):
        report = verify('运行 pytest', '通过', [fail, compact(other)])
        assert not report['ok'] and report['evidence_failed'], report
    named = compact(step('run_test', '退出码 1', name='alpha', folder='D1'))
    assert verify('运行测试', '通过', [named, step('run_test', '退出码 0', name='alpha')])['ok']
    old = '[已折叠] run_program({"program":"pytest"}) → 退出码 1'
    assert verify('运行 pytest', '通过', [old, step('run_program', '退出码 0', program='pytest', arguments=[])])['ok']
    print('P36 长测试参数反复折叠、同项复测与旧记录兼容 OK')


def versions():
    folder = Path(tempstore.mkdtemp('misc', prefix='p36-'))
    path = folder / 'doc.md'
    path.write_bytes(b'v1')
    args = dict(path=path.name, content='v1')
    sha = files_flow.version(b'v1')
    room = dict(id='lead', name='主管', level=2, workspace=str(folder))
    root = dict(id='root', target='lead', message='写入 doc.md', steps=[step('write_file', '已写入 doc.md', **args)],
                file_versions={workspace.version_key(path.resolve()):sha},
                succeeded_calls={Job._tool_fp('write_file', args):dict(after_sha=sha)})
    tree = dict(nodes=[root])
    def run():
        return verifier.verify_completion(tree, root, '已写入', verifier.build_ledger(tree), dict(rooms=[room]))
    assert run()['ok']
    from orchestra.runtime import _compact_steps
    long_args = dict(content='v1'*12000,path=path.name)
    root['succeeded_calls'][Job._tool_fp('write_file',long_args)]=dict(after_sha=sha)
    root['steps'],_ = _compact_steps([step('write_file','已写入 doc.md',**long_args)]+['后续']*7,threshold=100)
    assert run()['ok'] and len(root['steps'][1])<300
    path.write_bytes(b'v2')
    report = run()
    assert '失效' in report['repair_prompt'] and not report['evidence_failed'] and path.read_bytes()==b'v2'
    assert str(folder) not in str(report) and sha not in str(report)
    # 不把过程写入一律当交付。明确声明交付时，旧版本不能冒充当前文件。
    root['message'] = '核对共享稿'
    assert run()['ok']
    verifier.declare(root, '已写入', dict(claims=['write_file']))
    assert '失效' in run()['repair_prompt']
    room['deny_files'] = True
    assert not run()['ok'] and not run()['evidence_failed']
    print('P36 在盘回执比对、并发外改、撤权保护 OK')


def worker_deliveries():
    def child(ident, text, *writes):
        return dict(id=ident, target='A', parent='r', state='已完成', output=text,
                    evidence=[['write_file', dict(path=path, folder=folder, _write_epoch=epoch), '已写入', True]
                              for path, folder, epoch in writes])

    old = child('old', '旧稿', ('doc.md', '', 1))
    new = child('new', '修订稿', ('./doc.md', 'D1', 3))
    other = child('other', '附录', ('doc.md', 'D2', 2))
    index = child('index', '目录', ('index.md', '', 4))
    texts = [child('a', '建议甲'), child('b', '建议乙')]
    for pair in ([old, new], [new, old]):
        report = verify('让两位员工分别交付', '只有一人交付', children=[*pair, other, index, *texts])
        assert any('当前仅 1 名交付' in x for x in report['missing_items']), report
        assert [x for x in report['completed_items'] if x.startswith('A：')] == [
            'A：修订稿', 'A：附录', 'A：目录', 'A：建议甲', 'A：建议乙'], report

    legacy = [dict(n, finished_at=t, evidence=[['write_file', dict(path='doc.md'), '已写入', True]])
              for n, t in [(new, 20), (old, 10)]]
    report = verify('交付文件', '说明', children=legacy)
    assert 'A：修订稿' in report['completed_items'] and 'A：旧稿' not in report['completed_items'], report

    # 同一路径按写入序号，而不是节点列表或员工结束顺序核对在盘版本。
    folder = Path(tempstore.mkdtemp('misc', prefix='p36-'))
    path = folder / 'doc.md'
    path.write_bytes(b'new')
    room = dict(id='A', name='甲', level=2, workspace=str(folder))
    root = dict(id='r', target='lead', message='写入 doc.md')
    for node, content, stamp in [(old, b'old', 20), (new, b'new', 10)]:
        sha = files_flow.version(content)
        node.update(finished_at=stamp, file_versions={workspace.version_key(path.resolve()): sha})
        node['evidence'][0][1]['after_sha'] = sha
    new['evidence'].append(['run_test', dict(name='alpha', _write_epoch=3), '退出码 0', True])
    tree = dict(nodes=[root, new, old])
    ledger = verifier.build_ledger(tree, rooms={'A': room})
    def run():
        return verifier.verify_completion(tree, root, '已写入', ledger, dict(rooms=[room]))
    report = run()
    assert report['ok'] and report['completed_items'][0] == '甲：修订稿', report
    assert '自检已通过' in report['completed_items'], report
    assert [c['node'] for c in ledger['tool_calls']] == ['new', 'new', 'old']
    path.write_bytes(b'old')
    assert not run()['ok']

    rows = [dict(id='v2', node='b', name='说明', version=2), dict(id='v1', node='a', name='说明', version=1)]
    report = verify('交付成果', '说明', children=texts, artifacts=rows)
    assert report['completed_items'] == ['A：建议乙'], report
    print('P36 同员工多次交付按文件和成果版本筛选，保留独立文本且人数不重复 OK')


def repair():
    child = dict(id='c', target='A', parent='r', state='已完成', output='甲的译稿')
    empty = dict(child, target='B', id='b', output=' ')
    report = verify('让两位员工分别交付', '乙缺席', children=[child, empty])
    assert report['type']=='协作' and not report['ok'] and not report['can_auto_repair']
    assert verify('让两位员工分别交付', '齐备', children=[child, dict(empty,output='乙的译稿')])['ok']
    for i in range(3):
        report = verify('调研并注明来源', '已有结论', children=[child], attempts=i)
        assert report['can_auto_repair'] == (i < 2) and not report['evidence_failed']
        if i < 2:
            prompt = report['repair_prompt']
            assert all(s in prompt for s in ('保留已验收', '已有结论', '来源', 'A的交付')) and '补派' not in prompt
        else:
            assert not report['repair_prompt']
    print('P36 空交付剔除、原稿保留、仅返工缺口与次数上限 OK')


def incremental_delivery():
    current = step('run_test', '退出码 0', name='valid.py', _write_epoch=2)
    expired = step('run_test', '退出码 0', name='old.py', _write_epoch=1)
    write = step('write_file', '已写入', path='app.py', _write_epoch=2)
    failed = step('run_test', '退出码 1', name='bad.py', _write_epoch=2)
    report = verify('运行自检', '已核对。', [expired, write, current, failed])
    assert report['retest'] == dict(expired=['old.py'], failed=['bad.py']), report
    assert 'valid.py' not in report['repair_prompt'] and 'old.py' in report['repair_prompt']
    body = '已完成界面接入，仍缺实机环境。\n' + '实测 R1234567890abcd、Rabcdef12345678。\n'*80 + '请确认安装设备。'
    job = Mock(id='test', t=dict(write_epoch=2, files=[]))
    job.desk.lock = RLock()
    job.desk.folder = MagicMock()
    job.desk.folder.__truediv__.return_value.exists.return_value = True
    for field, partial in [('answer', None), ('result', '【部分完成】\n'+body)]:
        chat = dict(history=[])
        job.desk.load.return_value = chat
        row = dict(history_key='chat', deferred=True, **{field:body})
        Job._publish_history(job, dict(id='n', message='完成项目'), row, partial)
        assert chat['history'][0][field] == (partial or body)
    print('P76–77 仅返回失败及过期清单、工程报告与部分交付保留完整回执 OK')


def routing():
    def independent(tree, output, ledger):
        assert tree['independent_review'] is True
        tree['nodes'][0]['message'] = '副本'
        return {'pass':True}
    assert verify('请独立复核方案', '建议方案甲', check=independent)['ok']
    assert verify('部署到生产环境', '部署记录', check=independent)['risk']=='高'
    assert verify('调研部署到生产环境的方法', '路线一')['ok']
    assert verify('请分析部署到生产环境的风险和建议', '先备份')['ok']
    assert verify('请概括' + '长文'*1500, '摘要')['ok']
    assert verify('写入 app.py', '已写入', [step('write_file','已写入',path='app.py',content='x=1')])['ok']
    check = Mock(return_value={'pass':False,'missing':['补充复杂度']})
    report = verify('给出算法', '算法 A', check=check, criterion='说明复杂度以及各种边界条件')
    assert check.call_count==1 and not check.call_args.args[0].get('independent_review')
    assert not report['ok'] and '补充复杂度' in report['repair_prompt'] and not report['evidence_failed']
    report = verify('请独立复核', '待核验', check=Mock(return_value=None))
    assert not report['ok'] and not report['can_auto_repair'] and not report['evidence_failed']
    try:
        verify('请独立复核', '已有成果', check=Mock(side_effect=ConnectionError('断网')))
    except ConnectionError:
        pass
    else:
        raise AssertionError('不可拦截服务中断异常')
    print('P36 按需终审、副本隔离、无效结论与中断续办接口 OK')


if __name__ == '__main__':
    content()
    evidence()
    workspace_receipts()
    evidence_levels()
    explicit_fix()
    compact_tests()
    versions()
    worker_deliveries()
    repair()
    routing()
    incremental_delivery()
    print('Orchestra P36 本地验收与局部返工 OK')
