"""P36 离线验收：真实工具格式、局部补办、负面证据与模型调用边界。"""
import json
from pathlib import Path
import sys
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import acceptance, files_flow, verifier, workspace
from orchestra.runtime import Job


def step(tool, out, **args):
    return json.dumps([tool, args, out], ensure_ascii=False)


def verify(message, result, steps=(), *, check=None, criterion='', children=(), artifacts=(), attempts=0):
    root = dict(id='r', target='lead', message=message, steps=steps)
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
    assert not verify('翻译：你好', '已完成')['ok']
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
    assert verify('统计差异', '找到了差异', [step('run_program', '退出码 1', program='diff')])['ok']
    report = verify('写入 demo.py 并运行自检', '已写入', [success, write, cached])
    assert not report['ok'] and not report['evidence_failed'] and '失效' in report['repair_prompt']
    assert verify('写入 demo.py 并运行自检', '已写入', [write, success])['ok']
    assert not verify('写入 other.py', '完成', [write])['ok']
    assert not verify('写入文件', '完成', [step('write_file', '已写入', content='')])['ok']
    assert verify('创建空文件', '完成', [step('write_file', '已写入', content='')])['ok']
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
    room['deny_files'] = True
    assert not run()['ok'] and not run()['evidence_failed']
    print('P36 在盘回执比对、并发外改、撤权保护 OK')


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
    explicit_fix()
    compact_tests()
    versions()
    repair()
    routing()
    print('Orchestra P36 本地验收与局部返工 OK')
