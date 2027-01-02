"""P60 计时守恒、异常恢复、在途全局暂停和详情独立走时。"""
import subprocess
import threading
import time
from _orchestra_simple_check import Path, tempstore, shutil, setup_org, patch, reply, tasks, board
from _orchestra_p19_check import wait
from orchestra import org_advisor

ROOT = Path(__file__).resolve().parents[1]


def recovery(root):
    store = tasks.Store(root)
    t = tasks.create(dict(source='main', target='one', message='计时'), board.initial(), 1)
    t['created'] = 100
    with patch('orchestra.tasks.time.time', return_value=102):
        store.save(t)
    n = t['nodes'][0]
    t.update(status='执行中', run='test')
    n.update(state='执行中')
    with patch('orchestra.tasks.time.time', return_value=105):
        store.save(t,start=True)
    with patch('orchestra.tasks.time.time', return_value=115):
        store.save(t)
    with patch('orchestra.tasks.time.time', return_value=300):
        store.restore()
        diag = store.details(t['id'])['diagnostics']
    assert diag['wall_seconds'] == 200 and diag['run_seconds'] == 10,diag
    assert diag['node_times'][0]['work_seconds'] == 10
    for name, value in [('排队中',5),('执行中',10),('离线间隔',185)]:
        assert diag['time_by_state'][name] == value,diag
    parent = dict(id='a',state='等待子任务')
    child = dict(id='b',state='执行中',parent='a',action='delegate')
    tree = dict(current='b',nodes=[parent,child],status='执行中')
    org_advisor.record_phases(tree,0)
    child.update(state='已完成')
    org_advisor.record_phases(tree,20)
    parent.update(state='执行中')
    org_advisor.record_phases(tree,26.6)
    parent['_session_wait'] = True
    org_advisor.record_phases(tree,30)
    parent.pop('_session_wait')
    org_advisor.record_phases(tree,35)
    tree.update(status='部分完成',finished=True)
    org_advisor.record_phases(tree,40)
    assert tasks.node_clock(parent)['work_seconds'] == 15
    assert parent['wait_seconds'] == dict(queue=5,sub=20)


def inflight(root):
    hub, g = setup_org(root)
    entered, release = threading.Event(),threading.Event()

    def model(*args):
        entered.set()
        assert release.wait(10)
        return reply(result='已完成整理')

    try:
        with patch('orchestra.runtime.turn', side_effect=model):
            ident = hub.request(dict(op='queue',source='main',target='one',revision=g['revision'],
                                     message='整理工作记录'))['id']
            assert entered.wait(8)
            def detail():
                return hub.request(dict(op='task_detail',id=ident))['diagnostics']
            hub.request(dict(op='pause',value=True))
            a = detail()
            time.sleep(.12)
            b = detail()
            assert b['clock_state'] == '已暂停'
            assert a['time_by_state']['执行中'] == b['time_by_state']['执行中']
            assert b['wall_seconds']-a['wall_seconds'] >= .1
            assert a['node_times'] == b['node_times']
            hub.request(dict(op='pause',value=False))
            release.set()
            wait(hub,ident)
            d = detail()
            assert d['time_by_state']['已暂停'] >= .1
            assert abs(sum(d['time_by_state'].values())-d['wall_seconds']) < .001,d
            assert d['wall_seconds'] == detail()['wall_seconds'] and not d['clock_state']
            assert d['calls'] == 1
            for k in ('db_read','db_write','assembly','config','verification'):
                assert d['timings'][k] > 0,d['timings']
    finally:
        release.set()
        hub.close()


def frontend():
    js = (ROOT/'orchestra/task_center.js').read_text('utf8')
    subprocess.run(['node','-'], input=js+r"""
const assert=require('node:assert/strict');
let now=0;
const performance={now:()=>now};
function el(tag,text){return {textContent:text,classList:{add(){}}}}
const diag={time_by_state:{执行中:12,已暂停:2},wall_seconds:14,clock_state:'执行中'};
const live=TaskCenter.clock(diag,{finished:false});
now=90474;
live.tick();
assert.equal(live.textContent,'执行 1分42秒 · 总历时 1分44秒');
diag.clock_state='等待授权';
diag.time_by_state.等待授权=0;
assert.equal(TaskCenter.clockText(diag,7),'执行 12秒 · 总历时 21秒 · 等待授权 7秒');
const old=TaskCenter.clock({wall_seconds:2262},{finished:true});
assert.equal(old.textContent,'总历时 37分42秒');
assert.equal(old.tick,undefined);
""",encoding='utf8',check=True)


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc',prefix='orchestra-p60-'))
    try:
        frontend()
        recovery(root)
        inflight(root/'run')
    finally:
        shutil.rmtree(root,ignore_errors=True)
    print('Orchestra P60 OK')
