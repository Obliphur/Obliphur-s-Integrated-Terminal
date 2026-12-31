"""桌面提醒：任务快照决定待办，进程内投递记录不参与授权和任务恢复。"""
from collections import OrderedDict
import threading
import time


def identity(canvas, state):
    """运行中兄弟分支会更新任务版本，同一张授权单或信息表仍是同一个请求。"""
    approval = (state.get('approval') or {}).get('id')
    form = (state.get('form') or {}).get('id')
    if approval:
        kind, ref = 'approval', approval
    elif state.get('uncertain'):
        kind, ref = 'verify', state.get('rev')
    elif form and state.get('status') == '待确认':
        kind, ref = 'form', form
    else:
        kind, ref = state.get('status'), state.get('rev')
    return canvas, state['id'], kind, ref


def actionable(state):
    return not state.get('finished') and bool(state.get('approval') or state.get('uncertain') or
        state.get('question') or state.get('status') in ('待确认', '等待授权', '预算挂起'))


class Deliveries:
    """不存正文、账号和链接；查看只记回执，不清待办。"""
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = OrderedDict()
        self.pending = {}

    def begin(self, key):
        with self.lock:
            row = self.rows.get(key)
            if row and row.get('created'):
                return False
            self.rows.setdefault(key, {})['created'] = time.time()
            self.rows.move_to_end(key)
            return True

    def ready(self, key):
        with self.lock:
            row = self.rows.get(key)
            return bool(row and 'processed' not in row and 'seen' not in row)

    def mark(self, key, field):
        with self.lock:
            row = self.rows.get(key)
            if row is not None:
                row.setdefault(field, time.time())

    def for_task(self, canvas, task):
        with self.lock:
            return [dict(row) for key, row in reversed(self.rows.items()) if key[:2] == (canvas, task)][:8]

    def refresh(self, hub):
        # 在 Hub 锁内读取已恢复的任务，不重放系统通知，不获取正在执行的节点锁。
        pending = {}
        for cid, desk in hub.desks.items():
            if cid not in hub.index:
                continue
            for task, state in desk.states.items():
                if actionable(state):
                    key = identity(cid, dict(state))
                    pending[key] = dict(canvas=cid, id=task, name=hub.index[cid])
        with self.lock:
            for key, row in self.rows.items():
                if key[0] not in hub.index:
                    row.setdefault('processed', time.time())
                elif key not in pending and key[2] in ('待确认', '预算挂起', 'approval', 'form', 'verify'):
                    row.setdefault('processed', time.time())
            for key in pending:
                self.rows.setdefault(key, dict(restored=time.time()))
            self.pending = pending
            if len(self.rows) > len(pending) + 256:
                old = [k for k in self.rows if k not in pending]
                for key in old[:-256]:
                    del self.rows[key]
        return list(pending.values())
