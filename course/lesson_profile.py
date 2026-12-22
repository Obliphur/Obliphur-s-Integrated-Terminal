"""高考微课：保留长期累计量，结合近期作答决定下一步。只从已提交的检验计算。"""
from __future__ import annotations

from collections import Counter
from datetime import date


COUNTS = ('total', 'independent', 'passed', 'assisted', 'reviews')


def _day(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        return ''


def sessions(rows):
    """旧档每条独立保留。新档按场次、分项去重，重放以最后一次为准。"""
    groups = {}
    for i, row in enumerate(rows):
        groups.setdefault(row.get('session') or i, {})[row.get('part', 1)] = row
    return [list(group.values()) for group in groups.values()]


def verdict(group):
    eligible = [r for r in group if not r.get('excluded') and r.get('review_state') not in ('争议中', '已作废')]
    return next((r for r in reversed(eligible) if not r['passed']), (eligible or group)[-1])


def archive(raw, *, totals_only=False):
    raw = raw if isinstance(raw, dict) else {}
    result = {k: raw[k] if type(raw.get(k)) is int and raw[k] > 0 else 0 for k in COUNTS}
    result['points'] = {k: [v[0], v[1]] for k, v in raw.get('points', {}).items()
                        if isinstance(k, str) and isinstance(v, list) and len(v) == 2
                        and all(type(n) is int and n >= 0 for n in v)} if isinstance(raw.get('points'), dict) else {}
    for key in ('sessions', 'answer_ms', 'wait_ms'):
        result[key] = raw[key] if type(raw.get(key)) is int and raw[key] > 0 else 0
    result['upload_ms'] = raw['upload_ms'] if type(raw.get('upload_ms')) is int and raw['upload_ms'] > 0 else 0
    causes = raw.get('causes')
    result['causes'] = {k: v for k, v in causes.items() if isinstance(k, str) and 0 < len(k) <= 12
                        and type(v) is int and v > 0} if isinstance(causes, dict) else {}
    sub_tags = raw.get('sub_tags')
    result['sub_tags'] = {k: v for k, v in sub_tags.items() if isinstance(k, str) and 0 < len(k) <= 12
                          and type(v) is int and v > 0} if isinstance(sub_tags, dict) else {}
    for k in ('last_day', 'last_independent'):
        result[k] = _day(raw.get(k))
    if totals_only:
        return result
    result['records'] = [dict(row) for row in raw.get('records', [])
                         if isinstance(row, dict) and row.get('mode') in ('practice', 'test', 'variant', 'review')
                         and type(row.get('passed')) is bool]
    if isinstance(raw.get('legacy'), dict):
        result['legacy'] = archive(raw['legacy'], totals_only=True)
    return result


def accumulate(raw, rows):
    stats = archive(raw, totals_only=True)
    groups = sessions(rows)
    for group in groups:
        first = group[0]
        if first.get('session'):
            stats['sessions'] += 1
            for key in ('answer_ms', 'wait_ms'):
                stats[key] += first.get(key, 0)
            if type(first.get('upload_ms')) is int and first['upload_ms'] > 0:
                stats['upload_ms'] += first['upload_ms']
        for row in group:
            if row.get('review_state') in ('争议中', '已作废'):
                continue
            if row.get('point') and row['mode'] != 'practice' and not row.get('excluded'):
                counts = stats['points'].setdefault(row['point'], [0, 0])
                counts[0] += 1
                counts[1] += int(row['passed'])
    for row in (r for g in groups for r in g):
        if row.get('review_state') in ('争议中', '已作废'):
            continue
        day = _day(row['day'])
        stats['total'] += 1
        stats['last_day'] = max(day, stats['last_day'])
        if row.get('excluded') or row.get('review_state') in ('争议中', '已作废'):
            stats['assisted'] += int(row.get('excluded') == '关键提示')
            continue
        if row['mode'] != 'practice':
            stats['independent'] += 1
            if row['passed']:
                stats['passed'] += 1
                if row.get('complete', True):
                    stats['last_independent'] = max(day, stats['last_independent'])
                stats['reviews'] += int(row['mode'] == 'review')
        elif row['hint'] > 0:
            stats['assisted'] += 1
        if not row['passed'] and row['cause']:
            cause = row['cause']
            stats['causes'][cause] = stats['causes'].get(cause, 0) + 1
        if isinstance(row.get('sub_tags'), list):
            for st in row['sub_tags']:
                if isinstance(st, str) and 0 < len(st.strip()) <= 12:
                    k = st.strip()
                    stats['sub_tags'][k] = stats['sub_tags'].get(k, 0) + 1
    return stats


def lesson_profile(lesson, today):
    m = lesson['mastery']
    rows = m.get('history', [])
    stats = accumulate(m.get('archive'), rows)
    groups = sessions(rows)
    weak = [r.get('point') or f"第{r['part']}项" for r in groups[-1]
            if not r['passed'] and 'part' in r and not r.get('excluded') and r.get('review_state') != '争议中'] if groups else []
    pending = [r.get('point') or f"第{r['part']}项" for r in groups[-1]
               if (r.get('excluded') or r.get('review_state') == '争议中') and r.get('review_state') != '已作废'] if groups else []
    rows = [verdict(g) for g in groups if any(not r.get('excluded') and r.get('review_state') not in ('争议中', '已作废') for r in g)]
    independent = [r for r in rows if r['mode'] != 'practice']
    stats['recent'] = [r['passed'] for r in independent[-5:]]
    recent = rows[-1] if rows else None
    repeated = len(rows) >= 2 and not any(r['passed'] for r in rows[-2:])
    prep_record = lesson.get('studio', {}).get('prep', {})
    passed_prep = prep_record.get('passed') and prep_record.get('outcome') != 'ruled_out'
    prep_resolved = prep_record.get('outcome') in ('confirmed', 'ruled_out')
    last = stats['last_independent']
    elapsed = (date.fromisoformat(today) - date.fromisoformat(last)).days if last else 0
    level = m.get('level', 0)
    stale = elapsed > 14
    cause = recent['cause'] if recent and not recent['passed'] else ''
    cause_label = '（' + cause + '）' if cause else ''
    if m.get('active'):
        plan = (0, 'continue', '有一道题尚未提交')
    elif level in (4, 5) and '' < m.get('due', '') <= today:
        plan = (1, 'review', '已到延迟复验日，换个情境试试')
    elif repeated and not prep_resolved:
        plan = (2, 'prep', '最近两次都没通过' + cause_label + '，先检查前置知识')
    elif recent and not recent['passed']:
        plan = (3, 'variant' if m.get('source') else 'practice', '上次未通过' + cause_label + '，换道题验证')
    elif level < 4 and (level == 3 or lesson['status'] == 'done'):
        plan = (4, 'test', '已做辅助练习，试一次无提示作答' if level == 3 else '已学完，尚未独立验证')
    elif level >= 4 and stale:
        plan = (5, 'test', f'距离上次独立通过已有 {elapsed} 天，抽查记忆')
    else:
        plan = (6, 'lesson', '按课表继续')

    guide = difficulty = ''
    if repeated and not passed_prep:
        guide = '先用一个基础辨析检查前置概念，再拆成单步示例，不要直接跳到综合题。'
        difficulty = '用基础情境只检验一个关键步骤，保留本节核心考点。'
    elif recent and not recent['passed']:
        guide = '先用正反例对比澄清上一次的误区，再让学生解释关键一步。'
        difficulty = '保持核心要求，去掉无关干扰，聚焦上次出错的判断。'
    elif level == 3 or (recent and recent['hint'] > 0):
        guide = '逐步撤去提示，先让学生说出第一步及依据，等待回答再讲。'
        difficulty = '用条件明确的同类新题，要求自行选方法并说明依据。'
    elif level >= 4 and (stale or plan[1] == 'review'):
        guide = '从闭卷回忆和陌生例子开始，学生作答后再补讲。'
        difficulty = '换情境，考查能否不依靠记忆题面独立运用。'
    elif len(independent) >= 2 and all(r['passed'] for r in independent[-2:]):
        guide = '压缩重复讲解，重点追问适用边界和跨情境迁移。'
        difficulty = '增加一层条件转译，考查迁移；不要超出高中课程。'
    elif recent:
        guide = '让学生先解释解法依据，再补充边界条件。'
        difficulty = '保持难度，改变设问。'
    if cause and cause != '待确认':
        guide += f'上次错因记录：{cause}。先核对，勿当成定论。'
        difficulty += f'针对可能的{cause}，不在题干披露诊断。'
    st_map = stats.get('sub_tags') or {}
    if st_map.get('跳步失分', 0) >= 2:
        guide += '近期多次跳步失分，提醒学生保留关键中间式并完整拍入。'
    if st_map.get('涂改犹豫', 0) >= 2:
        guide += '近期涂改犹豫较多，可先让其口述第一步方案再落笔。'
    if st_map.get('单位/条件漏写', 0) >= 2:
        difficulty += '留意单位、反应条件与定义域等规范细节检查。'
    if weak or pending:
        focus = '待补强：' + '、'.join(dict.fromkeys(weak)) if weak else ''
        if pending:
            focus += ' 待短题确认：' + '、'.join(dict.fromkeys(pending))
            if not weak and not m.get('active'):
                plan = (3, 'test', '独立验证')
        plan = (*plan[:2], focus + '。' + plan[2])
        guide += focus + '。'
        difficulty += focus + '。仅针对上述目标出短题。'
    evidence = []
    if recent:
        day = _day(recent.get('day'))
        evidence.append((day + ' ' if day else '') + ('通过' if recent['passed'] else '未通过'))
        if recent.get('point'):
            evidence.append('目标：' + recent['point'])
        if recent.get('cause'):
            evidence.append('错因：' + recent['cause'])
        if recent.get('hint'):
            evidence.append('使用提示 L' + str(recent['hint']))
    if repeated:
        evidence.append('连续未通过场次：' + str(len(rows[-2:])))
    if passed_prep:
        evidence.append('前置诊断通过：' + (prep_record.get('focus') or '候选前置点'))
    elif prep_record.get('outcome') == 'ruled_out':
        evidence.append('短题排除候选错因：' + (prep_record.get('focus') or '前置点') + '，转查其他原因')
    elif prep_record.get('outcome') == 'inconclusive':
        evidence.append('短题证据不足，暂不调整掌握判断')
    stats.update(priority=plan[0], action=plan[1], reason=plan[2], evidence='；'.join(evidence), guide=guide, difficulty=difficulty)
    return stats


def summary(profiles):
    totals = {k: sum(p[k] for p in profiles) for k in COUNTS}
    causes = Counter()
    for p in profiles:
        causes.update(p['causes'])
    totals['causes'] = dict(causes.most_common(3))
    totals['tested'] = sum(p['independent'] > 0 for p in profiles)
    return totals
