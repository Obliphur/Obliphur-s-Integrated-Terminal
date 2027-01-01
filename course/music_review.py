"""音乐素养：仅在请求评判时，把本遍演奏压缩成可定位的差异。"""

import json
import statistics
from collections import defaultdict, deque

import ai_assist
from music_compare_worker import difference_summary
from .music_grader import _beats_per_measure, _match_take, _measure_number


_GUIDE = (
    "请直接向练习者指出本遍的优点、最值得改进的问题和具体练法，依据数据举例，勿复述分数。"
    "有谱时明确指出第几小节；无谱时按从1开始的音序或敲击序号定位，不得编造小节。"
    "每行[位置,应弹数,漏音MIDI(最多4个),最大相邻起音间隔偏差ms,最大按键时值偏差ms]。"
    "正为晚/长，负为早/短，null为未知。速度比为实弹每拍用时/练习每拍用时。"
    "节奏题忽略音高，仅音高题不评时间；没有证据的方面不要猜测。\n"
)


def review_data(ex, events):
    notes = sorted((n for n in ex.get('notes', []) if not n.get('rest')),
                   key=lambda n: (float(n['beat']), int(n['midi'])))
    mode = ex.get('review_mode', 'score')
    rhythm = mode == 'rhythm'
    pitch_only = mode == 'pitch'
    bpm = max(1, float(ex.get('practice_bpm') or ex.get('target_bpm') or ex.get('bpm') or 60))
    has_bars = mode == 'score' or bool(ex.get('time_sig'))
    meter = _beats_per_measure(ex.get('time_sig'))
    start = max(1, int(ex.get('start_measure') or 1))
    attacks, ends = [], {}
    held = defaultdict(deque)
    for e in sorted(events, key=lambda x: float(x['ts_ms'])):
        key, t = int(e['midi']), float(e['ts_ms'])
        if e['type'] == 'on':
            held[key].append(len(attacks))
            attacks.append({'midi': key, 'ts_ms': t})
        elif e['type'] == 'off' and held[key]:
            ends[held[key].popleft()] = t
    if not notes or not attacks:
        raise ValueError('缺少参考谱或未录到有效演奏。')
    if rhythm:
        pairs = {i: i for i in range(min(len(notes), len(attacks)))}
        estimates = []
    else:
        pairs, estimates = _match_take(notes, attacks, 60000 / bpm)
    beat_ms = statistics.median(estimates) if estimates and not pitch_only else 60000 / bpm
    rows, missing, gaps, holds = {}, [], [], []
    prev = None
    for i, n in enumerate(notes):
        beat = float(n['beat'])
        pos = _measure_number(n, meter, start) if has_bars else i + 1
        row = rows.setdefault(pos, [pos, 0, [], None, None])
        row[1] += 1
        if i not in pairs:
            missing.append(int(n['midi']))
            if len(row[2]) < 4:
                row[2].append(None if rhythm else int(n['midi']))
            continue
        if pitch_only:
            continue
        j = pairs[i]
        t = attacks[j]['ts_ms']
        if prev is not None:
            gap = t - prev[1] - (beat - prev[0]) * beat_ms
            gaps.append(gap / 1000)
            row[3] = max(round(gap), row[3] or 0, key=abs)
        prev = beat, t
        if j in ends and n.get('dur') and not rhythm:
            delta = ends[j] - t - float(n['dur']) * beat_ms
            holds.append(delta / 1000)
            row[4] = max(round(delta), row[4] or 0, key=abs)
    used = set(pairs.values())
    extra = [e['midi'] for j, e in enumerate(attacks) if j not in used]
    length = max(attacks[-1]['ts_ms'], max(ends.values(), default=0)) - attacks[0]['ts_ms']
    data = difference_summary(len(pairs), missing, extra, gaps, holds, length / 1000, beat_ms * bpm / 60000)
    if rhythm:
        data.pop('missing_pitch_counts')
        data.pop('extra_pitch_counts')
    if not estimates or pitch_only:
        data['summary'].pop('tempo_ratio_percent')
    data['练习'] = str(ex.get('title') or '')[:80]
    data['类型'] = '节奏' if rhythm else ('仅音高' if pitch_only else '实弹')
    data['位置'] = '小节' if has_bars else ('敲击序号' if rhythm else '音序')
    if pitch_only:
        data['summary'].pop('performance_duration_ms')
    else:
        data['练习BPM'] = bpm
    # 长谱优先保留首尾和偏差大的小节，整曲统计始终完整。
    selected = list(rows.values())
    if len(selected) > 64:
        selected = [selected[0], *sorted(selected[1:-1], key=lambda r: (len(r[2]), abs(r[3] or 0), abs(r[4] or 0)), reverse=True)[:62], selected[-1]]
        selected.sort()
    data['位置明细'] = selected
    return data


def review_performance(profile, exercise, events):
    data = review_data(exercise, events)
    task = _GUIDE + json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    result = ai_assist.subagent_invoke(profile, 'music_review', task, max_tokens=700, temperature=0.2, timeout=120)
    if not result:
        raise ValueError('模型未返回评判，请重试。')
    return result
