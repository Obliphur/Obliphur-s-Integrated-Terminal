# -*- coding: utf-8 -*-
"""记忆后台任务的本地工作量判断与占位校验；不持久化原始提示词或模型回复。"""
import hashlib
import json
from datetime import timedelta

import config
from . import comm_book
from .comm_memory import ROOM_MAP_MARKER

HOUR = 3_600_000


def digest(*parts):
    raw = json.dumps(parts, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def evidence_key(messages):
    return digest([(m.get('uid'), m.get('role'), m.get('ts'), m.get('text')) for m in messages])


def visible(messages, cfg):
    denied = comm_book.blocked(cfg)
    return [m for m in messages if m.get('role') in ('me', 'ai') and not m.get('hold')
            and 'pending_reply' not in m and m.get('uid') not in denied]


def evidence_current(owner, evidence):
    if not evidence:
        return True
    ids = {m.get('uid') for m in evidence}
    return evidence_key(visible([m for m in owner.messages if m.get('uid') in ids], owner.cfg)) == evidence_key(evidence)


def confirmed(owner, pid, field, ticket):
    """在工作线程等候现有异步写盘，只有读取到本次占位且仍为当前对象才可外发。"""
    owner.flush()
    stored = config.load_json_file(owner._chat_path(pid), {})
    return (isinstance(stored, dict) and isinstance(stored.get(field), dict)
            and stored[field].get('ticket') == ticket and owner.pid == pid
            and owner.cfg.get(field, {}).get('ticket') == ticket and owner.leader())


def live_text(cfg):
    return '\n'.join(line.strip() for line in str(cfg.get('mem_live') or '').splitlines()
                     if line.strip() and not line.strip().startswith(ROOM_MAP_MARKER))


def dream_work(cfg, messages, now):
    """旧实时事件和孤立问号都不是工作。回访越过宽限期时，只生成一次复核机会。"""
    state = cfg.get('dream_state') or {}
    day = now.date()
    now_ms = int(now.timestamp() * 1000)
    if (str(cfg.get('dream_day') or '') >= day.isoformat() or state.get('day', '') >= day.isoformat()
            or now_ms < comm_book._int(state.get('next'))):
        return None
    live = live_text(cfg)
    live_key = digest(live)
    live_at = comm_book._int(cfg.get('mem_live_ts'))
    fresh = live and live_key != state.get('live') and 0 <= now_ms - live_at < 24 * HOUR
    cutoff = (day - timedelta(days=3)).isoformat()
    due = [line for line in live.splitlines() if (m := comm_book.DUE.search(line))
           and comm_book._day(m[1]) and m[1] <= cutoff]
    review = digest(due)
    needs_review = due and state.get('review') != review
    marker = max(comm_book._int(cfg.get('clear_ts')), comm_book._int(state.get('seen')))
    if not marker:
        marker = comm_book._int(cfg.get('mem_upto'))
    evidence = visible([m for m in messages if int(m.get('ts') or 0) > marker], cfg)
    auto = str(cfg.get('mem_auto') or '')
    uncertain = '?' in auto or '？' in auto
    # 专注时长按整小时归档；空闲计时、日期字符串和动态状态文案不构成新证据。
    cond = cfg.get('cond_days') or {}
    row = cond.get(day.isoformat()) if isinstance(cond, dict) else None
    hours = comm_book._int(row[0]) // 3600 if isinstance(row, (list, tuple)) and len(row) == 2 else 0
    study = hours and hours != state.get('focus')
    if not (len(evidence) >= 6 or (uncertain and any(m['role'] == 'me' for m in evidence))
            or fresh or needs_review or study):
        return None
    recent = [dict(m) for m in evidence[-60:]]
    key = digest('dream-v1', auto, live, review, hours, evidence_key(recent))
    if key == state.get('key'):
        return None
    return recent, dict(key=key, live=live_key, review=review, focus=hours,
                        seen=max((int(m['ts']) for m in recent), default=marker))


def cleared(cfg):
    """清除内容与输入指纹，但不能用清空会话绕过已占用的当日自动请求额度。"""
    day = max((cfg.get('dream_state') or {}).get('day', ''), cfg.get('dream_day') or '')
    return {'day': day} if day else {}
