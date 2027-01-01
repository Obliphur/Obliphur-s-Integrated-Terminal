"""真实临时任务库与配置，模拟 500 次供应商计量，禁止外部请求。"""
import time
import json
from _orchestra_simple_check import Path, tempstore, shutil, setup_org, tasks
from orchestra import telemetry, task_config, delegation, context_assembler
from orchestra.runtime import Job


def check(root):
    hub, graph = setup_org(root)
    desk = hub.main

    def change(index, ref=''):
        return hub.request(dict(op='config_save', version=desk.catalog.stamp(), preset='custom', ref=ref,
                                name='员工', protocol='openai', base_url='http://localhost:11434/v1',
                                model='version'+str(index)))['ref']

    try:
        ref = change(0)
        graph['rooms'][2]['profile'] = ref
        graph = hub.request(dict(op='save_board', board=graph))
        job = Job(desk, dict(source='main', target='one', message='核对方案'), graph)
        t = job.t
        parent = t['nodes'][0]
        grants = {'开发':['delegate']}
        staff = [tasks.node('one', target, '分析', 'normal', parent['id'], 'delegate')
                 for target in ('two','design','sum')]
        t['nodes'].extend(staff)
        t.update(run='stress',status='执行中')
        store = desk.tasks
        store.save(t, start=True)
        events = [dict(prompt_tokens=100, prompt_tokens_details=dict(cached_tokens=60)),
                  dict(prompt_tokens=200, prompt_tokens_details=dict(cached_tokens=0)),
                  dict(prompt_tokens=300), None]
        with store.open() as db:
            for i in range(500):
                if i % 50 == 0:
                    db.commit()
                    before = delegation._events(job, parent, grants, staff)
                    change(i//50+1, ref)
                    job.check()
                    assert before != delegation._events(job, parent, grants, staff)
                n = staff[i%3]
                ctx = dict(_context_report=dict(window=200000), usage_events=[events[i%4]])
                if i%50 == 1:
                    n['steps'] = [json.dumps(['read_file', dict(path=f'a{k}.py'), 'x'*30000]) for k in range(8)]
                    out = context_assembler.assemble(t,n,job.rooms[n['target']],window=200000,protocol_tokens=22000)
                    assert len(out['message']) < 240000
                    ctx['_context_report'] = out['report']
                telemetry.finish(t,ctx,time.monotonic()-.125,'隐私样本','',failed=i%50==3)
                store._insert_turn(db,'stress',n['id'],'api',i,'profile',n['target'],(125,),ctx['_turn_audit'])
        store.save(t)
        diag = store.details(t['id'])['diagnostics']
        assert task_config.generation(t,'two') == 10
        assert len(diag['turns']) == 24 and len(diag['audit']) == 500
        assert diag['calls'] == 500 and diag['failures'] == 10 and diag['model_ms'] >= 62500
        assert diag['cache_counts'] == dict(measured=75000, covered=37500, hits=7500, positive=125,
                                            zero=125, missing=125, unmetered=125)
        assert '隐私样本' not in str(diag)
    finally:
        hub.close()


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-p59-'))
    try:
        check(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra P59 OK')
