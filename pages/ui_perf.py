"""仅开发模式记录界面耗时；不采集控件值，不写用户目录。"""

from collections import deque
from contextlib import contextmanager
import sys
from time import perf_counter

import config

recent = deque(maxlen=256)


def _record(stage, ms):
    recent.append((stage, round(ms, 2)))
    if sys.stderr is not None:
        try:
            print(f"[UI] {stage} {ms:.2f} ms", file=sys.stderr)
        except (OSError, ValueError):
            pass


@contextmanager
def measure(stage):
    if not config.dev_mode_enabled():
        yield
        return
    start = perf_counter()
    try:
        yield
    finally:
        _record(stage, (perf_counter() - start) * 1000)


def watch_loop(root):
    """测定时回调迟到量，不把正常等待时间当成卡顿。"""
    if not config.dev_allowed():
        return

    def tick(due=None):
        enabled = config.dev_mode_enabled()
        if enabled and due is not None:
            late = (perf_counter() - due) * 1000
            if late >= 50:
                _record("loop.late", late)
        delay = 100 if enabled else 1000
        root.after(delay, tick, perf_counter() + delay / 1000 if enabled else None)

    tick()
