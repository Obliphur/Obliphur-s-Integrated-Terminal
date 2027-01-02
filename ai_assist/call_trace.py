"""一次模型调用跨越多个请求（工具轮次），每个请求允许多个发送尝试。只记录脱敏时间和归属。"""
from contextlib import contextmanager
from datetime import datetime
from functools import wraps
import time
from uuid import uuid4


def millis(seconds):
    return max(0, round(seconds * 1000))


class Call:
    def __init__(self):
        self.started = time.monotonic()
        self.call_id = uuid4().hex
        self.request_id = ''
        self.attempt_id = ''
        self.first = self.returned = None
        self.sent = self.started
        self.attempts = 0
        self.tool_ms = 0
        self.tool_depth = 0
        self.logged = False

    def request(self):
        self.request_id = uuid4().hex
        self.attempts = 0

    def attempt(self):
        if not self.request_id:
            self.request()
        self.first = self.returned = None
        self.attempt_id = uuid4().hex
        self.sent = time.monotonic()
        self.attempts += 1

    def fields(self, timing):
        now = time.monotonic()
        fields = dict(call_id=self.call_id, request_id=self.request_id, attempt_id=self.attempt_id)
        if timing:
            if 'probe_cached' in timing:
                fields['probe_cached'] = timing['probe_cached']
            if 'probe' in timing:
                fields['probe_ms'] = millis(timing['probe'])
            if 'launch' in timing:
                self.sent = timing['launch']
                if 'spawned' in timing:
                    fields['spawn_ms'] = millis(timing['spawned'] - self.sent)
                self.returned = timing.get('returned')
        if not self.logged:
            fields['prepare_ms'] = millis((self.sent if self.attempt_id else now) - self.started)
        if self.first is not None:
            fields['first_ms'] = millis(self.first - self.sent)
            fields['generation_ms'] = millis((self.returned or now) - self.first)
        if self.attempt_id:
            fields['send_ms'] = millis((self.returned or now) - self.sent)
        if self.returned is not None:
            fields['parse_ms'] = millis(now - self.returned)
        self.logged = True
        return fields


def metadata(profile):
    call = profile.get('_call_trace')
    return dict(origin=profile.get('_origin', 'oit'), module=profile.get('_module', ''),
                is_bg=profile.get('_is_bg'), trace=call.fields(profile.get('_cli_timing')) if call else None)


def _duration(profile, call, success):
    from . import usage_log
    now = datetime.now()
    row = dict(usage_version=4, event_type='duration', ts=now.isoformat(timespec='seconds'),
               day=now.date().isoformat(), call_id=call.call_id, elapsed_ms=millis(time.monotonic()-call.started),
               origin=profile['_origin'], module=profile['_module'], category=profile['_category'],
               is_bg=profile.get('_is_bg', usage_log.is_background_task(profile.get('_task'))),
               outcome='成功' if success else '失败', tool_ms=call.tool_ms)
    usage_log._append_row(row)


def traced(fn):
    """只复制配置外层；工具子请求和协议回退继承同一个计时器，不污染下次调用。"""
    @wraps(fn)
    def run(profile, *args, **kwargs):
        if profile.get('_call_trace'):
            return fn(profile, *args, **kwargs)
        call = Call()
        from . import usage_log
        origin = 'orchestra' if profile.get('_origin') == 'orchestra' else 'oit'
        category = usage_log.category_of(profile.get('_task'), bool(profile.get('_course')))
        module = profile.get('_module') or ('practice' if profile.get('_practice') else category)
        if origin == 'orchestra':
            module = 'orchestra'
        elif module not in ('practice', 'course', 'comm', 'memory', 'other'):
            module = 'other'
        category = {'memory': 'comm', 'practice': 'course', 'orchestra': 'other'}.get(module, module)
        profile = dict(profile, _call_trace=call, _origin=origin, _module=module, _category=category)
        success = False
        try:
            result = fn(profile, *args, **kwargs)
            success = True
            return result
        except Exception:
            if fn.__module__.endswith('ai_cli') and not call.logged:
                from .request_policy import record
                record(profile, call.started, '未发出', 'CLI', '0图', '准备失败')
            raise
        finally:
            if call.logged:
                try:
                    _duration(profile, call, success)
                except Exception:
                    pass  # 诊断失败不重放模型请求
    return run


@contextmanager
def tool_time(profile):
    call = profile.get('_call_trace')
    if not call:
        yield
        return
    start = time.monotonic()
    call.tool_depth += 1
    try:
        yield
    finally:
        call.tool_depth -= 1
        if not call.tool_depth:
            call.tool_ms += millis(time.monotonic() - start)
