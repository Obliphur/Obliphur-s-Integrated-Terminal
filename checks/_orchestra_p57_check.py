"""自检执行、压缩与验收来源。"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra import acceptance, verifier, work_state


def check():
    for program, prefix in [('python', ['-B']), ('python.exe', ['-u']), ('py', ['-3.11','-B']),
                            ('python3.11', ['-X', 'utf8']), ('python', ['-Wignore', '-Bu'])]:
        for target in ['checks/_mc_resources_check.py', 'checks/_mc_native_check.py']:
            args = dict(program=program, arguments=prefix+[target], folder='D1')
            node = dict(id='n', target='one', steps=[])
            work_state.receipt(node, dict(tool='run_program', args=args), '退出码 0\nOK', ok=True, write_epoch=4)
            fields = node['evidence'][0][1]
            assert fields['_test_targets'] == [target] and fields['_write_epoch'] == 4
            ledger = verifier.build_ledger(dict(nodes=[json.loads(json.dumps(node))]))
            assert 'run_test' in ledger['succeeded_tools']
            call = ledger['tool_calls'][0]
            assert acceptance._test_covers(dict(target=target), call)
            assert not acceptance._test_covers(dict(target='checks/_unrelated_check.py'), call)
            assert acceptance.check_runs([call], dict(write_epoch=4))[2]
            assert acceptance.check_runs([call], dict(write_epoch=5))[1]
    command = '执行 python -B checks/_mc_native_check.py'
    assert acceptance._requested_tests(command)[0]['target'] == 'checks/_mc_native_check.py'
    assert 'run_test' in verifier.extract_requirements(command)['required_ops']
    for args in [['-c', 'print("OK")', 'test_a.py'], ['--version', 'test_a.py'],
                 ['-m', 'pytest', '--collect-only'], ['-B', 'test_a.py', '--help'], ['-m', 'other', 'test_a.py'], ['other.py', 'test_a.py'], ['-X']]:
        assert not acceptance.test_receipt('run_program', dict(program='python', arguments=args))
    for runner in ('pytest', 'unittest'):
        cov = acceptance.test_coverage('run_program', dict(program='py', arguments=['-3.11','-B','-m',runner,'abc']))
        assert cov['_test_targets'] == ['abc'] and cov['_test_runner'] == runner
    assert not verifier.successful('run_program', 'OK')
    assert not verifier.successful('run_program', '退出码 1\nOK')
    req = verifier.extract_requirements('修改文件并运行自检')
    ops = ['create_artifact', 'review_artifact']
    verifier.enrich_requirements(req, dict(required_ops=ops), [])
    assert not set(ops).intersection(req['required_ops'])
    assert req['suggested_ops'] == ops and 'run_test' in req['required_ops']
    explicit = verifier.extract_requirements('创建独立成果并提交审核')
    assert set(ops).issubset(explicit['required_ops'])


if __name__ == '__main__':
    check()
    print('Orchestra P57 OK')
