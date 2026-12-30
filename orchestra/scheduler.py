"""P19 配置级并发槽位与 429 冷却排队。"""
import hashlib
import itertools
import re
import threading
import time
from contextlib import contextmanager
from difflib import SequenceMatcher

_COND = threading.Condition()
_ACTIVE = {}
_WAITING = {}
_PAUSED = set()
_COOLDOWN = {}
_NEXT = itertools.count()
RANK = {'high': 0, 'normal': 1, 'background': 2}


def wake():
    with _COND:
        _COND.notify_all()


def identity(ref, provider, cfg):
    # 凭据只在内存中取摘要，不落库。CLI 无显式账号时共用本机登录态。
    if provider in ('codex', 'claude', 'agy'):
        return provider, str(cfg.get('account_id') or cfg.get('account') or 'local')
    key = str(cfg.get('api_key') or '').strip()
    return provider, hashlib.sha256(key.encode()).digest() if key else ref


def limit(graph, ref):
    return graph.get('profile_limits', {}).get(ref, {}).get('max_concurrency', graph.get('max_concurrency', 2))


def cooldown(key, seconds=60):
    with _COND:
        _COOLDOWN[key] = max(_COOLDOWN.get(key, 0), time.monotonic() + seconds)
        _COND.notify_all()


def cooling(key):
    with _COND:
        delay = _COOLDOWN.get(key, 0) - time.monotonic()
        if delay <= 0:
            _COOLDOWN.pop(key, None)
        return max(delay, 0)


@contextmanager
def acquire(key, limit=2, cancel=None, timeout=60, priority='normal', on_wait=None, cooldown_seconds=60, paused=None):
    remaining = float(timeout)
    last = time.monotonic()
    ticket = (RANK[priority], next(_NEXT), limit)
    notified = False
    with _COND:
        waiting = _WAITING.setdefault(key, [])
        waiting.append(ticket)
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError('已取消')
                now = time.monotonic()
                is_paused = bool(paused and paused())
                # 上一段等待是否计时取决于等待开始时的状态，不能把恢复前最后
                # 一次睡眠算作排队，也不能抹掉进入暂停前已等的时间。
                if ticket not in _PAUSED:
                    remaining -= max(0.0, now - last)
                last = now
                if is_paused:
                    # 暂停期间冻结排队计时，并避免暂停任务取得或占用配置槽位。
                    _PAUSED.add(ticket)
                    if not notified and on_wait:
                        on_wait('已暂停，排队计时冻结')
                        notified = True
                    _COND.wait(0.15)
                    continue
                _PAUSED.discard(ticket)
                if remaining <= 0:
                    raise RuntimeError('等待配置空闲超时')
                active = _ACTIVE.get(key, [])
                delay = cooling(key)
                eligible = [t for t in waiting if t not in _PAUSED]
                capacity = min(x[2] for x in active + eligible) if (active or eligible) else limit
                if (not delay and eligible and min(eligible) == ticket and len(active) < capacity
                        and (priority != 'background' or not active)):
                    _ACTIVE.setdefault(key, []).append(ticket)
                    break
                if not notified and on_wait:
                    on_wait('配置冷却排队' if delay else '等待配置空闲')
                    notified = True
                _COND.wait(min(.15, remaining, delay or .15))
        finally:
            _PAUSED.discard(ticket)
            waiting.remove(ticket)
            if not waiting:
                del _WAITING[key]
            _COND.notify_all()
    try:
        yield
    except Exception as exc:
        if any(s in str(exc).lower() for s in ('429', 'rate limit', 'too many requests', '限流', 'quota')):
            cooldown(key, cooldown_seconds)
        raise
    finally:
        with _COND:
            _ACTIVE[key].remove(ticket)
            if not _ACTIVE[key]:
                del _ACTIVE[key]
            _COND.notify_all()


def room_turn(store, kind, room, ref, rates, slots, chat, prompt, folder, ctx, *, cooldown_seconds=60):
    """非任务调用共用相同的账号槽位和计量口径。"""
    from . import engine, metering
    key = identity(ref, chat['provider'], ctx['profile'])
    priority = 'background' if kind == 'memory' else 'normal'
    with acquire(key, slots, ctx['cancel'], ctx['timeout'], priority, cooldown_seconds=cooldown_seconds):
        start = time.monotonic()
        raw = None
        try:
            raw, _, _ = engine.turn(chat, prompt, folder / 'empty', ctx)
            return raw
        finally:
            if store is not None:
                elapsed = int((time.monotonic() - start) * 1000)
                usage = metering.measure(ctx, prompt, raw, rates, failed=raw is None)
                store.record_background(kind, room, ref, chat['provider'],
                                        (elapsed, len(prompt), len(raw or ''), *usage))


def lightweight(node):
    return bool(node.get('lightweight') or re.match(r'^\s*[【\[]?(简单核对|状态汇总|格式转换|纯规则辅助|轻量任务)', node['message']))


def stalled(n, raw):
    # 对比最近三轮，实际工具结果、用户答复或下属交付发生变化时重新计数。
    recent = n.setdefault('recent_turns', [])
    step = n['steps'][-1] if n['steps'] else ''
    progress = hashlib.sha256(step.encode()).hexdigest()
    reply = ''.join(str(raw).split())[:1600]
    recent.append([reply, progress])
    del recent[:-3]
    if len(recent) < 3:
        return False
    previous = recent[:-1]
    # 工具签名是指纹列表，不能做文本相似度比较。新参数或正常答复应先获得一次执行机会。
    tool = isinstance(raw, list)
    repeated = all(r == reply or (not tool and SequenceMatcher(None, r, reply).ratio() >= .94) for r, _ in previous)
    error = not tool and step.startswith('工具调用提示') and not any(r.startswith('[') for r,_ in previous)
    return ((repeated and previous[-1][1] == progress) or
            (error and all(p == progress for _, p in previous)))
