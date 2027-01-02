"""CLI 续接校验：持久化分支摘要，不保存聊天正文。"""
import hashlib
import json
import time


MAX_SESSIONS = 40
MAX_AGE = 30 * 86400


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:32]


def profile_id(profile, path):
    return digest([str(path)] + [str(profile.get(k) or '') for k in (
        'config_id', 'provider', 'preset', 'base_url', 'protocol', 'command', 'family')])


def expired(state, now):
    updated = state.get('updated') if isinstance(state, dict) else None
    return type(updated) is not int or not 0 <= now - updated < MAX_AGE


def prune(store, now):
    for key, state in list(store.items()):
        if expired(state, now):
            store.pop(key, None)
    while len(store) >= MAX_SESSIONS:
        store.pop(next(iter(store)), None)


def local_sessions(raw):
    """聊天文件只保留有效续接凭据、分支摘要和累计计量基线，不携带额外内容。"""
    if not isinstance(raw, dict):
        return {}
    now = int(time.time())
    result = {}
    for key, state in raw.copy().items():
        if not isinstance(key, str) or not key or len(key) > 512 or expired(state, now):
            continue
        names = ('id', 'sig', 'model', 'profile', 'history_hash')
        if not all(isinstance(state.get(k), str) and len(state[k]) <= 512 and
                   (k == 'model' or state[k]) for k in names):
            continue
        row = {k: state[k] for k in (*names, 'updated')}
        totals = state.get('agy_totals')
        if (isinstance(totals, list) and len(totals) == 3 and
                all(type(n) is int and n >= 0 or (i == 2 and n is None) for i, n in enumerate(totals))):
            row['agy_totals'] = list(totals)
            extra = state.get('agy_extra')
            if isinstance(extra, dict):
                row['agy_extra'] = {k: extra[k] for k in ('cache_read_tokens', 'thinking_tokens')
                                    if type(extra.get(k)) is int and extra[k] >= 0}
        if len(result) >= MAX_SESSIONS:
            result.pop(next(iter(result)))
        result[key] = row
    return result


def history(rows):
    """散列每个已确认的可见气泡；画像、环境、时间等本轮附加信息不参与。"""
    return [digest([role, text]) for role, text in rows if text and role in ('user', 'assistant')]


def valid(state, current):
    """历史必须恰好等于上次提交的可见记录加完整回答，不允许错过中间轮次。"""
    return isinstance(current, list) and state.get('history_hash') == digest(current)


def capture(state, hashes, reply, limit=512):
    """保存恢复所需的预期历史；分条未完整交付、拒绝与静默均不续接。"""
    parts = reply if isinstance(reply, list) else [reply]
    answers = history(('assistant', str(part or '').strip()) for part in parts)
    if answers:
        state['history_hash'] = digest((hashes + answers)[-limit:])
