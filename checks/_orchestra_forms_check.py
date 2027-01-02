"""P53：信息表实调度离线回归，不打开网站、不发系统提醒。"""
import json
import shutil
import time
from collections import Counter
from unittest.mock import patch

from _orchestra_p14_check import Desk, Hub, setup_org, tool, wait_task
import tempstore
from orchestra import communications, forms, tasks, tool_registry, workspace


def reject(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError('预期拒绝：' + fn.__name__)


def reply(**obj):
    return json.dumps(obj, ensure_ascii=False), 'mock', '模拟'


def ask(fields, message='补充业务信息'):
    return reply(**tool('ask_user', message=message, fields=fields))


def field(key='choice', kind='text', **kwargs):
    return dict(id=key, type=kind, label='项目名称', **kwargs)


def check():
    for url in ('http://example.org', 'https://a@b.example.org', 'https://login.example.org?foo',
                'https://example.org#foo', 'https://example.org:8110', 'https://localhost/',
                'https://127.0.0.1', 'https://example.org/../path', 'https://example.org/\\a',
                'https://example.org/%00', 'https://example.org/\n', 'https://example.org/reset/example'):
        reject(forms.safe_url, url)
    for fields in ([], [field('password')], [field('otp')], [field(), field()],
                   [field('passcode')], [field(kind='select', options=['请输入验证码'])],
                   [field(kind='number', min=5, max=4)], [field(default='token=sample')],
                   [field(kind='login', url='https://example.org', default=True)],
                   [field(when=dict(field='choice', value=True))], [field(kind='login', url='https://example.org?code=test')]):
        reject(forms.normalize, '填写', fields)
    reject(forms.arguments, dict(message='请输入验证码'))
    first = dict(id='a', parent='root', state='待确认', user_form=dict(id='info'))
    second = dict(id='b', parent='root', state='等待授权')
    group = [first, second]
    assert communications.batch_waiting(dict(nodes=group), group) is second
    declarations = [field('a', 'select', options=['甲', '乙'], default='甲'), field('b', 'boolean', default=False),
                    field('c', 'multi', options=['甲', '乙'], default='["甲"]'), field('d', 'number', min=0, max=8),
                    field('e', 'date'), field('f', 'time'), field('g', 'file'), field('h', 'directory'),
                    field('i', 'text', when=dict(field='b', value='true')), field('j', 'textarea', required=False)]
    args = tool_registry.normalize(tool('ask_user', message='填表', fields=declarations), workspace.OPS)['args']
    assert args['fields'][2]['default'] == ['甲'] and args['fields'][1]['default'] is False
    values = dict(a='甲', b=False, c=['乙'], d=0, e='2028-02-29', f='12:23', g='a.txt', h='dir', i='隐藏内容')
    assert 'i' not in forms._validate(args['fields'], values)
    cond = forms.normalize('选择计划', [declarations[2], field('save', 'boolean', when=dict(field='c', value='乙'))])
    reject(forms._validate, cond['fields'], dict(c=['乙']))
    assert forms._validate(cond['fields'], dict(c=['甲', '乙'], save=False))['save'] is False
    for change in [dict(a='丙'), dict(b=1), dict(c=['甲', '甲']), dict(d=float('nan')), dict(d=True),
                   dict(e='2027-02-29'), dict(f='24:00'), dict(j='password=invalid'), dict(z='unknown')]:
        reject(forms._validate, args['fields'], dict(values, **change))
    print('字段类型、默认值、敏感内容拦截、条件与公开 HTTPS 链接校验 OK')


def scheduler(root):
    hub, graph = setup_org(root)
    folder = hub.main.folder
    for row in graph['relations']:
        row['actions'].append('supervise')
    graph['relations'][-1]['actions'].append('delegate')
    graph = hub.request(dict(op='save_board', board=graph))

    def send():
        return hub.request(dict(op='queue', source='main', target='one', message='整理资料', reset=True,
                                revision=graph['revision']))['id']

    def wait(tid, status='待确认'):
        state = wait_task(hub, tid, status)
        end = time.monotonic()+4
        while tid in hub.jobs and time.monotonic() < end:
            time.sleep(.01)
        assert tid not in hub.jobs
        return state

    def request(state, **data):
        return dict(dict(op='respond', rev=state['rev'], id=state['id'], form_id=state['form']['id']), **data)

    fields = [field('name'), field('web', 'login', url='https://example.org/login')]
    try:
        with patch('orchestra.runtime.turn', return_value=ask(fields)):
            tid = send()
            state = wait(tid)
            assert state['form']['fields'] == [dict(f, required=True) for f in fields]
            assert tasks.poll_row(state)['form'] == state['form']
            assert not state['approval'] and state['calls'] == 1
        hub.close()
        hub = Hub(Desk(folder))
        assert wait(tid)['form'] == state['form']
        reject(hub.request, dict(op='respond', rev=state['rev'], id=tid, message='普通回复'))
        reject(hub.request, request(state, form_id='bad', values=dict(name='甲', web=True)))
        reject(hub.request, request(state, values=dict(name='甲', web=False)))
        reject(hub.request, request(state, values=dict(name='乙', web=1)))
        reject(hub.request, request(state, values=dict(name='普通值', web=True), rev=0))
        reject(hub.request, dict(op='approve', rev=state['rev'], id=tid, approval='bad', accept=True))
        with patch('webbrowser.open', return_value=True) as browser:
            hub.request(request(state, op='form_open', field='web', url='https://invalid.example.com'))
            browser.assert_called_once_with('https://example.org/login', new=2)
        assert wait(tid)['rev'] == state['rev']
        ok = request(state, values=dict(name='指定的内部名称', web=True))
        with patch('orchestra.runtime.turn', return_value=reply(result='已整理')) as turn:
            hub.request(ok)
            final = wait(tid, '已完成')
            msg = turn.call_args.args[1]
            assert final['runs'] == 2 and '指定的内部名称' in msg and '未经程序验证' in msg
            assert not final.get('form') and not final['approval'] and not final['scoped_approvals']
        reject(hub.request, ok)
        history = hub.request(dict(op='task_detail', id=tid))['timeline']
        assert not any('指定的内部名称' in e['summary'] for e in history)
        print('重启保留、链接不等于提交、校验版本与原任务恢复、审批隔离、时间线脱敏 OK')

        with patch('orchestra.runtime.turn', side_effect=[ask(fields), ask(fields), reply(result='已改用现有信息')]) as turn:
            tid = send()
            state = wait(tid)
            hub.request(request(state, declined=True, values={}))
            wait(tid, '已完成')
            assert turn.call_count == 3 and '用户已经拒绝' in turn.call_args.args[1]
        with patch('orchestra.runtime.turn', return_value=ask(fields)):
            tid = send()
            state = wait(tid)
            hub.request(dict(op='cancel', id=tid, rev=state['rev']))
            reject(hub.request, request(state, declined=True, values={}))
            assert not hub.main.tasks.load(tid)['nodes'][0].get('user_form')
        print('拒绝后不重复申请、取消清理 OK')

        with patch('orchestra.runtime.turn', return_value=ask([field('f', 'file'), field('d', 'directory')])):
            tid = send()
            state = wait(tid)
        window = object()
        with patch.object(hub, 'window', window, create=True), patch('win32_dialogs.open_file', return_value='D:/demo.txt') as file, \
                patch('win32_dialogs.pick_directory', return_value='D:/demo') as folder_picker:
            for fid, picker, expected in [('f', file, 'D:/demo.txt'), ('d', folder_picker, 'D:/demo')]:
                picked = hub.request(request(state, op='form_open', field=fid))
                assert picked == dict(value=expected) and picker.call_args.kwargs['parent'] is window
        assert wait(tid)['rev'] == state['rev'] and not state['approval']
        hub.request(dict(op='cancel', id=tid, rev=state['rev']))
        calls = Counter()
        def model(chat, msg, *args):
            name = chat['target']
            if '【主管审议】' in msg:
                calls['review'] += 1
                assert '信息表' in msg
                return reply(reply='user:需要本人补充')
            calls[name] += 1
            if name == 'one':
                if calls[name] == 1:
                    return reply(tool='dispatch_plan', args=dict(wait=True, steps=[
                        dict(id='first', target='开发', message='整理甲'), dict(id='other', target='设计', message='整理乙'),
                        dict(id='independent', target='审查', message='核实乙', depends_on=['other']),
                        dict(id='after', target='汇总', message='核实甲', depends_on=['first'])]))
                return reply(result='已汇总')
            if name in ('two', 'rev'):
                if calls[name] == 1:
                    return ask([field()], '需要补充'+name)
                assert ('开发单独值' in msg) == (name == 'two') and ('审查单独值' in msg) == (name == 'rev')
            return reply(result=name+'成果')
        with patch('orchestra.runtime.turn', side_effect=model):
            tid = send()
            state = wait(tid)
            assert calls == Counter(one=1, two=1, design=1, rev=1, review=2), calls
            rows = state['form']['fields']
            assert len(rows) == 2 and len({r['id'] for r in rows}) == 2
            values = {f['id']: ('开发单独值' if '开发' in f['label'] else '审查单独值') for f in rows}
            hub.request(request(state, values=values))
            wait(tid, '已完成')
            assert calls == Counter(one=2, two=2, design=1, rev=2, review=2, sum=1), calls
        print('同主管并行表单合并、独立后续分支先行、按节点隔离答复、依赖项恢复 OK')

        with patch('orchestra.runtime.turn', return_value=ask(fields)):
            before = wait(send())
        graph['relations'].append(dict(source='one', target='main', actions=['notice']))
        graph = hub.request(dict(op='save_board', board=graph))
        with patch('webbrowser.open') as browser:
            reject(hub.request, request(before, op='form_open', field='web'))
            reject(hub.request, request(before, values=dict(name='乙', web=True)))
            browser.assert_not_called()
        hub.request(dict(op='cancel', id=before['id'], rev=before['rev']))
        with patch('orchestra.runtime.turn', side_effect=[ask(fields), reply(result='仅内部处理')]) as turn:
            wait(send(), '已完成')
            assert '没有发送权限' in turn.call_args.args[1]
        print('直接通信白名单拒绝越权收集 OK')
    finally:
        hub.close()


if __name__ == '__main__':
    check()
    root = tempstore.mkdtemp('misc', prefix='orchestra-forms-')
    try:
        from pathlib import Path
        scheduler(Path(root))
    finally:
        shutil.rmtree(root)
    print('Orchestra 信息表 OK')
