"""节点时钟与历史区间回放。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra import tasks, org_advisor


def check():
    assert tasks.run_seconds([(15, 30), (0, 20), (10, 12), (35, 50), (50, None)]) == 45
    assert round(tasks.run_seconds([(1798812231.609, 1798814493.7)])) == 2262
    job = dict(status='执行中')
    for time, status in [(0,'执行中'), (30,'已暂停'), (50,'等待授权'), (60,'执行中')]:
        job['status'] = status
        org_advisor.task_clock(job, time)
    org_advisor.task_clock(job, 65)
    org_advisor.task_clock(job, 85, restart=True)
    job['finished'] = True
    org_advisor.task_clock(job, 90)
    org_advisor.task_clock(job, 100)
    clock = job['task_clock']
    assert [clock[k] for k in ('执行中','已暂停','等待授权','离线间隔')] == [40,20,10,20]
    parent = dict(id='p', message='测试', target='one', state='等待子任务', started_at=10, calls=8)
    child = dict(id='c', target='two', parent='p', action='delegate', state='执行中', started_at=760, calls=2)
    tree = dict(current='c', status='执行中', created=0, nodes=[parent, child])
    org_advisor.record_phases(tree, 760)
    states = tasks.compute_room_states(tree)[0]
    assert states['two']['started_at'] == 760 and states['two']['calls'] == 2
    assert tasks.clock_seconds(states['two'], 1370) == 610
    tree['_clock_paused'] = True
    org_advisor.record_phases(tree, 1370)
    assert tasks.clock_seconds(tasks.compute_room_states(tree)[0]['two'], 1500) == 610
    tree.pop('_clock_paused')
    org_advisor.record_phases(tree, 1500)
    org_advisor.record_phases(tree, 1500)
    child.update(state='已完成', finished_at=1510)
    parent.update(state='执行中')
    org_advisor.record_phases(tree, 1510)
    assert tasks.clock_seconds(tasks.node_clock(child), 9999) == 620
    assert tasks.node_clock(parent)['wait_seconds']['sub'] == 620
    tree.update(status='已完成', finished=True)
    org_advisor.record_phases(tree, 1530)
    assert tasks.node_clock(parent)['work_seconds'] == 20
    assert child['phase_spans'] == [('work',760,1370),('work',1500,1510)]
    assert parent['phase_spans'] == [('sub',760,1370),('sub',1500,1510),('work',1510,1530)]
    assert tasks.compute_room_states(tree)[0] == {}


if __name__ == '__main__':
    check()
    print('Orchestra P55 OK')
