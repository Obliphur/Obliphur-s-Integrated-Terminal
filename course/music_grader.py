# -*- coding: utf-8 -*-
"""音乐素养 Stage 0 客观评分器：100 分制（合格 ≥ 75 / 优秀 ≥ 90）与一票否决硬门槛。"""

from __future__ import annotations

import statistics
from bisect import bisect_left
from collections import deque

from .grading import (
    EXCELLENCE_LINE,
    PASS_LINE,
    classify_grade,
    format_threshold_line,
    get_grade_thresholds,
)


def _beats_per_measure(time_sig: str) -> float:
    try:
        parts = str(time_sig or "4/4").split("/")
        num = int(parts[0])
        den = int(parts[1]) if len(parts) > 1 else 4
        return max(0.5, float(num) * (4.0 / max(1, den)))
    except Exception:
        return 4.0


def _measure_number(note: dict, meter: float, start: int) -> int:
    return int(note.get("measure") or start + int(float(note["beat"]) // meter))


def grade_theory_session(results: list[dict], unit_id: str = "0.1") -> dict:
    if not results:
        return {
            "score": 0.0,
            "grade": "fail",
            "hard_gate_failed": ["未完成任何题目"],
            "breakdown": {"accuracy": 0.0, "fluency": 0.0},
            "highlights": [],
            "weaknesses": ["本次未作答"],
            "weak_items": [],
        }

    total = len(results)
    correct_count = sum(1 for r in results if r.get("correct"))
    acc_score = 70.0 * (correct_count / total)

    fluencies: list[float] = []
    core_total = 0
    core_wrong = 0
    weak_items: list[dict] = []
    wrong_ear = 0
    wrong_staff = 0

    for r in results:
        ok = bool(r.get("correct"))
        kind = str(r.get("kind") or "")
        is_ear = kind.startswith("ear_")
        is_core = bool(r.get("is_core_staff"))
        if is_core:
            core_total += 1
            if not ok:
                core_wrong += 1
        if not ok:
            if is_ear:
                wrong_ear += 1
            else:
                wrong_staff += 1
            weak_items.append({
                "kind": kind,
                "prompt": str(r.get("prompt") or ""),
                "target": r.get("target") or {},
            })
            fluencies.append(0.0)
            continue

        if is_ear:
            replays = int(r.get("replays", 0) or 0)
            if replays <= 1:
                fluencies.append(1.0)
            elif replays == 2:
                fluencies.append(0.55)
            else:
                fluencies.append(0.25)
        else:
            resp_ms = float(r.get("response_ms", 2500.0) or 2500.0)
            if resp_ms <= 3500.0:
                fluencies.append(1.0)
            else:
                fluencies.append(max(0.2, 1.0 - (resp_ms - 3500.0) / 6500.0))

    fluency_score = 30.0 * (sum(fluencies) / total)
    total_score = round(min(100.0, max(0.0, acc_score + fluency_score)), 1)

    hard_gates: list[str] = []
    if core_total > 0 and (core_wrong / core_total) > 0.25:
        hard_gates.append(f"核心音区识谱错误率 {round(core_wrong * 100 / core_total)}%（超过 25% 硬门槛）")

    grade = classify_grade(total_score, hard_gates, course="music")

    highlights: list[str] = []
    weaknesses: list[str] = []
    acc_pct = round(correct_count * 100 / total)
    if acc_pct >= 90:
        highlights.append(f"Unit {unit_id} 乐理/练耳正确率达 {acc_pct}%")
    if fluency_score >= 26.0:
        highlights.append("识谱与听辨反应流畅")
    if wrong_staff > 0:
        weaknesses.append(f"识谱/按音错 {wrong_staff} 题，已加入错题巩固")
    if wrong_ear > 0:
        weaknesses.append(f"练耳听辨错 {wrong_ear} 题，建议控制重听次数再判断")
    if not highlights and grade != "fail":
        highlights.append(f"Unit {unit_id} 基础概念达标")

    return {
        "score": total_score,
        "grade": grade,
        "hard_gate_failed": hard_gates,
        "breakdown": {
            "accuracy": round(acc_score, 1),
            "fluency": round(fluency_score, 1),
        },
        "highlights": highlights,
        "weaknesses": weaknesses,
        "weak_items": weak_items,
    }


def grade_rhythm_tap(
    expected_beats: list[float],
    tapped_ms: list[float],
    bpm: float = 66.0,
    expected_durs: list[float] | None = None,
    tapped_durs_ms: list[float] | None = None,
) -> dict:
    if not expected_beats:
        return {"score": 100.0, "passed": True, "offset_ms_avg": 0.0}
    if not tapped_ms:
        return {"score": 0.0, "passed": False, "offset_ms_avg": 999.0}
    beat_ms = 60000.0 / max(30.0, float(bpm))
    t0 = float(tapped_ms[0])
    rel = [float(t) - t0 for t in tapped_ms]
    exp_ms = [(float(b) - float(expected_beats[0])) * beat_ms for b in expected_beats]

    used = set()
    diffs: list[float] = []
    dur_scores: list[float] = []
    matched = 0
    tol = beat_ms * 0.38
    has_durs = bool(expected_durs and tapped_durs_ms and len(expected_durs) == len(expected_beats))
    for e_idx, em in enumerate(exp_ms):
        best_i = None
        best_d = 1e9
        for i, rm in enumerate(rel):
            if i in used:
                continue
            d = abs(rm - em)
            if d < best_d:
                best_d = d
                best_i = i
        if best_i is not None and best_d <= tol:
            used.add(best_i)
            matched += 1
            diffs.append(best_d)
            if has_durs and best_i < len(tapped_durs_ms or ()):
                exp_d = max(80.0, float((expected_durs or ())[e_idx]) * beat_ms)
                act_d = max(0.0, float((tapped_durs_ms or ())[best_i]))
                ratio = act_d / exp_d
                dur_scores.append(1.0 if 0.55 <= ratio <= 1.45 else max(0.0, 1.0 - abs(ratio - 1.0)))

    count_penalty = abs(len(rel) - len(exp_ms)) * 8.0
    match_ratio = matched / len(exp_ms)
    avg_err = statistics.mean(diffs) if diffs else tol
    timing_bonus = max(0.0, 1.0 - avg_err / tol) * 25.0
    base_score = match_ratio * 75.0 + timing_bonus
    if dur_scores:
        dur_avg = statistics.mean(dur_scores)
        base_score = base_score * 0.8 + (dur_avg * 100.0) * 0.2
    score = round(max(0.0, min(100.0, base_score - count_penalty)), 1)
    pass_line, _ = get_grade_thresholds("music")
    out = {
        "score": score,
        "passed": score >= pass_line,
        "offset_ms_avg": round(avg_err, 1),
    }
    if dur_scores:
        out["duration_accuracy"] = round(statistics.mean(dur_scores), 3)
    return out


def grade_melody_playback(expected_midis: list[int], played_midis: list[int]) -> dict:
    if not expected_midis:
        return {"score": 100.0, "passed": True, "matched": 0, "total": 0}
    if not played_midis:
        return {"score": 0.0, "passed": False, "matched": 0, "total": len(expected_midis)}
    exp_seq = [int(x) for x in expected_midis]
    ply_seq = [int(x) for x in played_midis]
    m, n = len(exp_seq), len(ply_seq)
    dp = [0] * (n + 1)
    for i in range(1, m + 1):
        prev = 0
        for j in range(1, n + 1):
            cur = dp[j]
            if exp_seq[i - 1] == ply_seq[j - 1]:
                dp[j] = prev + 1
            else:
                dp[j] = max(dp[j], dp[j - 1])
            prev = cur
    matched = dp[n]
    extra_penalty = max(0, len(ply_seq) - len(exp_seq)) * 10.0
    score = round(max(0.0, (matched / len(exp_seq)) * 100.0 - extra_penalty), 1)
    pass_line, _ = get_grade_thresholds("music")
    return {
        "score": score,
        "passed": score >= pass_line and matched >= len(exp_seq) - 1,
        "matched": matched,
        "total": len(exp_seq),
    }


def _align_performance(beat_groups: list[list[tuple[int, dict]]], notes_on: list[dict], beat_ms: float) -> dict[int, int]:
    """按拍做最长子序列对齐；返回谱面索引到唯一落键索引的映射。"""
    pitches = [int(note["midi"]) for note in notes_on]
    # best[j] 是前 j 个落键能取得的最大命中数及其回溯链。跳过整拍或任意落键都不消耗另一侧。
    best = [(0, None)] * (len(pitches) + 1)
    for group in beat_groups:
        expected: dict[int, list[int]] = {}
        for ei, note in group:
            expected.setdefault(int(note["midi"]), []).append(ei)
        recent = {m: deque(maxlen=len(indices)) for m, indices in expected.items()}
        previous = best.copy()
        for ri, midi in enumerate(pitches):
            if best[ri][0] > best[ri + 1][0]:
                best[ri + 1] = best[ri]
            if midi not in expected:
                continue
            # 每种音高只需保留本拍所需数量的最近落键。取最后 k 个能为前面各拍留下最长前缀。
            recent[midi].append(ri)
            hits = sorted((r, e) for m, keys in recent.items() for r, e in zip(keys, expected[m]))
            for k, (start, _) in enumerate(reversed(hits), 1):
                count, path = previous[start]
                if count + k > best[ri + 1][0]:
                    best[ri + 1] = (count + k, (path, hits[-k:]))

    matched: dict[int, int] = {}
    path = best[-1][1]
    while path is not None:
        path, hits = path
        for ri, ei in hits:
            matched[ei] = ri

    # 仅在相邻拍交界处补回轻微抢拍或迟落的音。只用原始对齐作锚，避免补配向多拍传播。
    anchors = {matched[ei]: gi for gi, group in enumerate(beat_groups) for ei, _ in group if ei in matched}
    keys = sorted(anchors)
    tolerance_ms = min(120.0, beat_ms * 0.25)
    for ri, midi in enumerate(pitches):
        if ri in anchors:
            continue
        pos = bisect_left(keys, ri)
        candidates = []
        if pos < len(keys):
            candidates.append((keys[pos], anchors[keys[pos]] + 1))
        if pos:
            candidates.append((keys[pos - 1], anchors[keys[pos - 1]] - 1))
        for anchor, gi in candidates:
            if not 0 <= gi < len(beat_groups):
                continue
            if abs(float(notes_on[ri]["ts_ms"]) - float(notes_on[anchor]["ts_ms"])) > tolerance_ms:
                continue
            ei = next((i for i, n in beat_groups[gi] if i not in matched and int(n["midi"]) == midi), None)
            if ei is not None:
                matched[ei] = ri
                break
    return matched


def _match_take(exp_sorted, notes_on, target_beat_ms):
    """本地打分与模型复盘沿用同一组拍位匹配和速度样本。"""
    beat_groups: list[list[tuple[int, dict]]] = []
    for ei, en in enumerate(exp_sorted):
        b = float(en["beat"])
        if beat_groups and abs(b - float(beat_groups[-1][0][1]["beat"])) <= 1e-3:
            beat_groups[-1].append((ei, en))
        else:
            beat_groups.append([(ei, en)])

    matched = _align_performance(beat_groups, notes_on, target_beat_ms)
    matched_pairs = sorted(matched.items())
    beat_ms_estimates: list[float] = []
    for k in range(1, len(matched_pairs)):
        pei, pri = matched_pairs[k - 1]
        ei, ri = matched_pairs[k]
        db = float(exp_sorted[ei]["beat"]) - float(exp_sorted[pei]["beat"])
        dt = float(notes_on[ri]["ts_ms"]) - float(notes_on[pri]["ts_ms"])
        if db > 0.1 and dt > 0:
            beat_ms_estimates.append(dt / db)

    return matched, beat_ms_estimates


def grade_performance_take(
    expected_notes: list[dict],
    recorded_events: list[dict],
    target_bpm: float = 60.0,
    kind: str = "repertoire",
    articulation: str = "normal",
    time_sig: str = "4/4",
    start_measure: int = 1,
) -> dict:
    if not expected_notes:
        return {
            "score": 0.0,
            "grade": "fail",
            "hard_gate_failed": ["无参考乐谱音符"],
            "breakdown": {"pitch": 0.0, "rhythm": 0.0, "touch": 0.0},
            "achieved_bpm": 0.0,
            "speed_ratio": 0.0,
            "pitch_error_rate": 1.0,
            "long_pauses": 0,
            "red_measures": [],
            "note_results": [],
            "highlights": [],
            "weaknesses": ["未检测到演奏数据"],
        }

    notes_on = [e for e in (recorded_events or []) if e.get("type") == "on"]
    notes_off = [e for e in (recorded_events or []) if e.get("type") == "off"]
    if not notes_on:
        return {
            "score": 0.0,
            "grade": "fail",
            "hard_gate_failed": ["未录到有效 MIDI 音符"],
            "breakdown": {"pitch": 0.0, "rhythm": 0.0, "touch": 0.0},
            "achieved_bpm": 0.0,
            "speed_ratio": 0.0,
            "pitch_error_rate": 1.0,
            "long_pauses": 0,
            "red_measures": [start_measure],
            "note_results": [{"index": i, "ok": False} for i in range(len(expected_notes))],
            "highlights": [],
            "weaknesses": ["未录到有效按键"],
        }

    notes_on = sorted(notes_on, key=lambda x: float(x.get("ts_ms", 0.0)))
    exp_sorted = sorted(expected_notes, key=lambda x: (float(x["beat"]), int(x["midi"])))
    bpm_target = max(30.0, float(target_bpm or 60.0))
    bpm_measures = _beats_per_measure(time_sig)

    # 1. 同拍和弦内部无序，拍与拍之间按演奏顺序对齐。
    note_results: list[dict] = []
    red_measures_set: set[int] = set()

    target_beat_ms = 60000.0 / bpm_target
    matched, beat_ms_estimates = _match_take(exp_sorted, notes_on, target_beat_ms)
    matched_pairs = sorted(matched.items())
    for ei, en in enumerate(exp_sorted):
        ok = ei in matched
        note_results.append({"index": ei, "midi": int(en["midi"]), "beat": en["beat"], "ok": ok})
        if not ok:
            red_measures_set.add(_measure_number(en, bpm_measures, start_measure))

    extra_wrong = max(0, len(notes_on) - len(matched_pairs))
    matched_count = len(matched_pairs)
    total_exp = len(exp_sorted)
    pitch_acc = matched_count / total_exp
    extra_penalty = min(0.25, (extra_wrong / max(1, total_exp)) * 0.35)
    pitch_error_rate = max(0.0, 1.0 - pitch_acc + extra_penalty * 0.5)
    pitch_score = max(0.0, 40.0 * (pitch_acc - extra_penalty))

    # 2. 估算实际速度 & 节奏稳度 & 停顿检测（用相邻音符局部时距评估，避免单次停顿或首音错弹导致后续小节连片飘红）
    if beat_ms_estimates:
        est_beat_ms = statistics.median(beat_ms_estimates)
        achieved_bpm = round(60000.0 / max(150.0, est_beat_ms), 1)
    else:
        est_beat_ms = target_beat_ms
        achieved_bpm = round(bpm_target, 1) if matched_count >= 1 else 0.0

    speed_ratio = achieved_bpm / bpm_target if bpm_target > 0 else 0.0

    timing_errors: list[float] = []
    long_pauses = 0
    prev_pair = None
    denom_ms = max(150.0, est_beat_ms)
    for ei, ri in matched_pairs:
        if prev_pair is not None:
            pei, pri = prev_pair
            exp_gap_beats = float(exp_sorted[ei]["beat"]) - float(exp_sorted[pei]["beat"])
            act_gap_beats = (float(notes_on[ri]["ts_ms"]) - float(notes_on[pri]["ts_ms"])) / denom_ms
            err_beats = abs(act_gap_beats - exp_gap_beats)
            timing_errors.append(min(err_beats, 2.5))
            if err_beats > 0.45:
                measure_no = _measure_number(exp_sorted[ei], bpm_measures, start_measure)
                red_measures_set.add(measure_no)
            if act_gap_beats - exp_gap_beats > 2.0:
                long_pauses += 1
                measure_no = _measure_number(exp_sorted[ei], bpm_measures, start_measure)
                red_measures_set.add(measure_no)
        else:
            timing_errors.append(0.0)
        prev_pair = (ei, ri)

    if timing_errors:
        avg_err_beats = statistics.mean(timing_errors)
        rhythm_ratio = max(0.0, 1.0 - avg_err_beats / 0.55)
    else:
        rhythm_ratio = 0.0
    pause_penalty = long_pauses * 8.0
    rhythm_score = max(0.0, 45.0 * rhythm_ratio * min(1.0, matched_count / max(1, total_exp * 0.6)) - pause_penalty)

    # 3. 时值与粘连干净度（15 分）
    off_by_midi: dict[int, list[float]] = {}
    for off in notes_off:
        off_by_midi.setdefault(int(off["midi"]), []).append(float(off["ts_ms"]))
    for ts_list in off_by_midi.values():
        ts_list.sort()

    overlap_issues = 0
    dur_matches = 0
    dur_checked = 0
    articulation_checks = 0
    articulation_hits = 0
    half_idx = max(1, len(matched_pairs) // 2)
    for idx in range(len(matched_pairs) - 1):
        ei, ri = matched_pairs[idx]
        nei, nri = matched_pairs[idx + 1]
        if float(exp_sorted[nei]["beat"]) <= float(exp_sorted[ei]["beat"]):
            continue
        on_t = float(notes_on[ri]["ts_ms"])
        next_on_t = float(notes_on[nri]["ts_ms"])
        m = int(notes_on[ri]["midi"])
        cand_offs = off_by_midi.get(m) or []
        off_t = next((t for t in cand_offs if t >= on_t), None)
        if off_t is not None:
            dur_checked += 1
            actual_dur = off_t - on_t
            exp_dur_ms = float(exp_sorted[ei]["dur"]) * est_beat_ms
            if articulation == "legato_staccato":
                articulation_checks += 1
                ratio = actual_dur / max(1.0, exp_dur_ms)
                if (idx < half_idx and ratio >= 0.80) or (idx >= half_idx and ratio <= 0.65):
                    articulation_hits += 1
            # 另一声部提前起音时，谱面要求保留的长音不算粘连。
            elif off_t - max(next_on_t, on_t + exp_dur_ms) > 260.0:
                overlap_issues += 1
            if 0.35 * exp_dur_ms <= actual_dur <= 1.65 * exp_dur_ms:
                dur_matches += 1

    if dur_checked > 0:
        if articulation == "legato_staccato" and articulation_checks > 0:
            touch_ratio = (dur_matches / dur_checked) * 0.4 + (articulation_hits / articulation_checks) * 0.6
        else:
            touch_ratio = (dur_matches / dur_checked) - (overlap_issues * 0.12)
        touch_score = max(0.0, min(15.0, 15.0 * touch_ratio))
    else:
        touch_score = 12.0 if matched_count == total_exp else 8.0 * pitch_acc

    total_score = round(min(100.0, max(0.0, pitch_score + rhythm_score + touch_score)), 1)

    # 4. 硬门槛判定
    hard_gates: list[str] = []
    if kind == "sight_reading":
        if long_pauses >= 2:
            hard_gates.append(f"视奏中途停顿超过 2 拍达 {long_pauses} 次")
        if pitch_error_rate > 0.20:
            hard_gates.append(f"视奏错音率 {round(pitch_error_rate * 100)}%（超过 20% 硬门槛）")
    else:
        if pitch_error_rate > 0.25:
            hard_gates.append(f"错音率 {round(pitch_error_rate * 100)}%（超过 25% 硬门槛）")
        if speed_ratio < 0.75:
            hard_gates.append(f"演奏速度仅达目标速度 {round(speed_ratio * 100)}%（低于 75%）")

    pass_line, _ = get_grade_thresholds("music")
    if kind != "sight_reading" and not hard_gates and total_score >= pass_line and speed_ratio < 0.85:
        hard_gates.append(f"速度 {achieved_bpm} BPM 未达目标速度 85% 合格线")
    grade = classify_grade(total_score, hard_gates, course="music", excellent_extra=(speed_ratio >= 1.0))

    highlights: list[str] = []
    weaknesses: list[str] = []
    if pitch_acc >= 0.92:
        highlights.append(f"音准稳定（命中 {matched_count}/{total_exp} 音）")
    if rhythm_score >= 38.0 and long_pauses == 0:
        highlights.append(f"节拍稳健不断拍（约 {achieved_bpm} BPM）")
    if red_measures_set:
        ms = "、".join(f"第{m}小节" for m in sorted(red_measures_set)[:4])
        weaknesses.append(f"{ms}出现错音或节奏波动")
    if overlap_issues > 0:
        weaknesses.append("部分音符抬手偏慢，注意避免前音粘连")
    if speed_ratio < 1.0 and grade == "pass":
        weaknesses.append(f"当前速度 {achieved_bpm} BPM（目标 {int(bpm_target)} BPM），可再提速冲刺优秀线")

    # 3.5 演奏表现力分析（力度动态范围 + 连断控制，不影响原有硬门槛，提供高阶演奏反馈）
    velocities = [int(notes_on[ri].get("vel") or notes_on[ri].get("velocity") or 0) for _, ri in matched_pairs]
    valid_vels = [v for v in velocities if v > 0]
    if len(valid_vels) >= 4:
        vel_span = max(valid_vels) - min(valid_vels)
        vel_std = statistics.pstdev(valid_vels)
        dynamics_level = "丰富" if vel_span >= 28 and vel_std >= 8 else ("平稳" if vel_span >= 12 else "单一")
    else:
        vel_span = 0
        dynamics_level = "未采集"

    if dynamics_level == "丰富":
        highlights.append(f"力度层次清晰（动态跨度 {vel_span}）")
    elif dynamics_level == "单一" and len(valid_vels) >= 6:
        weaknesses.append("力度起伏偏平，可尝试做乐句渐强渐弱（cresc./dim.）")

    return {
        "score": total_score,
        "grade": grade,
        "hard_gate_failed": hard_gates,
        "breakdown": {
            "pitch": round(pitch_score, 1),
            "rhythm": round(rhythm_score, 1),
            "touch": round(touch_score, 1),
        },
        "expression": {
            "dynamics_level": dynamics_level,
            "velocity_span": vel_span,
        },
        "achieved_bpm": achieved_bpm,
        "speed_ratio": round(speed_ratio, 3),
        "pitch_error_rate": round(pitch_error_rate, 3),
        "long_pauses": long_pauses,
        "red_measures": sorted(red_measures_set),
        "note_results": note_results,
        "highlights": highlights,
        "weaknesses": weaknesses,
    }


def format_inspection_prompt(report: dict) -> str:
    """把课程日报格式化为客观简报，交给当前人设在沟通中检验。"""
    grade_cn = {"fail": "未达标", "pass": "合格", "excellent": "优秀"}.get(report.get("overall_grade"), "待定")
    lines = [
        f"[课程每日交卷 · 音乐素养] 日期：{report.get('date', '')}",
        f"综合评分：{report.get('overall_score', 0)} 分（{grade_cn} | {format_threshold_line('music')}）",
        f"完成项目：{report.get('summary_text', '')}",
    ]
    gates = report.get("hard_gate_failed") or []
    if gates:
        lines.append("触发硬门槛：" + "；".join(gates))
    hls = report.get("highlights") or []
    if hls:
        lines.append("今日亮点：" + "；".join(hls))
    lines.append(f"头号短板：{report.get('top_weakness', '无')}")
    lines.append("请按你的风格对这份客观成绩单进行简短检验与点评，并指出明天热身要盯紧的点。")
    return "\n".join(lines)
