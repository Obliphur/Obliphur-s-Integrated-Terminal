# -*- coding: utf-8 -*-
"""程序化无限生成引擎：每次不重样的视奏乐谱 + 动态随机乐理与练耳题库（Stage 0–4）。"""

from __future__ import annotations

import copy
import random

from .music_stage0 import (
    _make_chord_drill,
    _make_ear_direction,
    _make_ear_interval,
    _make_ear_melody,
    _make_ear_rhythm,
    _make_ear_step_skip,
    _make_note_drill,
    _make_staff_drill,
    _weak_to_drill,
)

_SYS_RNG = random.SystemRandom()

_SCALES = {
    "C_maj": [0, 2, 4, 5, 7, 9, 11],
    "G_maj": [7, 9, 11, 0, 2, 4, 6],
    "F_maj": [5, 7, 9, 10, 0, 2, 4],
    "D_maj": [2, 4, 6, 7, 9, 11, 1],
    "A_min": [9, 11, 0, 2, 4, 5, 7],
    "A_maj": [9, 11, 1, 2, 4, 6, 8],
    "Bb_maj": [10, 0, 2, 3, 5, 7, 9],
    "Eb_maj": [3, 5, 7, 8, 10, 0, 2],
}

_KEY_LABELS = {
    "C_maj": "C大调",
    "G_maj": "G大调(1#)",
    "F_maj": "F大调(1b)",
    "D_maj": "D大调(2#)",
    "A_min": "a小调",
    "A_maj": "A大调(3#)",
    "Bb_maj": "Bb大调(2b)",
    "Eb_maj": "Eb大调(3b)",
}


def _resolve_seed(seed: int | None) -> int:
    if seed is not None:
        return int(seed)
    return _SYS_RNG.randint(1, 2**31 - 1)


def _scale_pitches(key_name: str, low: int, high: int) -> list[int]:
    pcs = set(_SCALES.get(key_name, _SCALES["C_maj"]))
    return [m for m in range(low, high + 1) if (m % 12) in pcs]


def _nearest_in_scale(target: int, pool: list[int]) -> int:
    return min(pool, key=lambda x: abs(x - target))


def _melody_walk(rng: random.Random, pool: list[int], durs: list[float], end_tonic_pc: int, start_idx: int | None = None) -> list[tuple[int, float]]:
    if not pool:
        return []
    idx = start_idx if start_idx is not None else rng.randrange(len(pool))
    idx = max(0, min(len(pool) - 1, idx))
    out: list[tuple[int, float]] = []
    for k, d in enumerate(durs):
        if k == len(durs) - 1:
            tonics = [m for m in pool if m % 12 == end_tonic_pc]
            m = min(tonics, key=lambda x: abs(x - pool[idx])) if tonics else pool[idx]
        else:
            step = rng.choice([-2, -1, -1, 0, 1, 1, 2])
            idx = max(0, min(len(pool) - 1, idx + step))
            m = pool[idx]
        out.append((m, float(d)))
    return out


def _rhythm_bars(rng: random.Random, num_bars: int, beats_per_bar: int, mode: str) -> list[list[float]]:
    patterns_4_basic = [[1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 2.0], [2.0, 1.0, 1.0], [2.0, 2.0]]
    patterns_4_eighth = [[1.0, 0.5, 0.5, 1.0, 1.0], [0.5, 0.5, 1.0, 2.0], [1.0, 1.0, 0.5, 0.5, 1.0], [1.0, 1.0, 2.0]]
    patterns_4_dotted = [[1.5, 0.5, 1.0, 1.0], [0.5, 1.5, 1.0, 1.0], [1.0, 1.5, 0.5, 1.0], [1.5, 0.5, 2.0]]
    patterns_3 = [[1.0, 1.0, 1.0], [2.0, 1.0], [1.0, 0.5, 0.5, 1.0]]

    bars: list[list[float]] = []
    for b in range(num_bars):
        if b == num_bars - 1:
            bars.append([float(beats_per_bar)] if beats_per_bar == 3 else [2.0, 2.0])
            continue
        if beats_per_bar == 3:
            bars.append(list(rng.choice(patterns_3)))
        elif mode == "basic":
            bars.append(list(rng.choice(patterns_4_basic)))
        elif mode == "eighth":
            bars.append(list(rng.choice(patterns_4_eighth)))
        else:
            bars.append(list(rng.choice(patterns_4_dotted)))
    return bars


def generate_sight_reading(unit_id: str, seed: int | None = None) -> dict:
    """按单元规则程序化生成不重样的合法视奏乐谱（seed=None 时每次全新随机）。"""
    uid = str(unit_id or "0.1")
    used_seed = _resolve_seed(seed)
    rng = random.Random(used_seed)

    # 默认参数
    stage = int(uid.split(".")[0]) if "." in uid and uid.split(".")[0].isdigit() else 0
    notes: list[dict] = []

    if uid == "0.1":
        key_name, clef, time_sig, bpm, bars_n = "C_maj", "treble", "4/4", 60, 4
        pool = [60, 62, 64, 65, 67]
        bars = _rhythm_bars(rng, bars_n, 4, "basic")
        durs = [d for bar in bars for d in bar]
        walk = _melody_walk(rng, pool, durs, 0, start_idx=0)
        beat = 0.0
        for m, d in walk:
            notes.append({"midi": m, "beat": beat, "dur": d, "hand": "R", "finger": {60:1,62:2,64:3,65:4,67:5}[m]})
            beat += d
        tips = "右手五指位（C4–G4），看准节奏后稳拍推进，错音不停车。"

    elif uid == "0.2":
        key_name, clef, bpm = "C_maj", "treble", 66
        use_34 = rng.choice([False, True])
        time_sig = "3/4" if use_34 else "4/4"
        bars = _rhythm_bars(rng, 4, 3 if use_34 else 4, "eighth")
        pool = _scale_pitches("C_maj", 60, 76)
        walk = _melody_walk(rng, pool, [d for bar in bars for d in bar], 0, start_idx=2)
        beat = 0.0
        for m, d in walk:
            notes.append({"midi": m, "beat": beat, "dur": d, "hand": "R"})
            beat += d
        tips = f"高音谱表视奏（{time_sig}），遇到八分音符均匀分成半拍。"

    elif uid == "0.3":
        key_name, time_sig, bpm = "C_maj", "4/4", 66
        alternate = rng.choice([True, False])
        clef = "grand" if alternate else "bass"
        bars = _rhythm_bars(rng, 4, 4, "basic")
        lh_pool = _scale_pitches("C_maj", 48, 60)
        rh_pool = _scale_pitches("C_maj", 60, 72)
        beat = 0.0
        for bi, bar in enumerate(bars):
            hand = "R" if (alternate and bi % 2 == 0) else "L"
            pool = rh_pool if hand == "R" else lh_pool
            walk = _melody_walk(rng, pool, bar, 0 if bi == len(bars) - 1 else pool[0] % 12)
            for m, d in walk:
                notes.append({"midi": m, "beat": beat, "dur": d, "hand": hand})
                beat += d
        tips = "低音谱号与交替声部视奏，注意锚点 C3/F3/C4。"

    elif uid == "0.4":
        key_name, clef, time_sig, bpm = "C_maj", "grand", "4/4", 68
        bars = _rhythm_bars(rng, 4, 4, "eighth")
        prog = rng.choice([[48, 53, 55, 48], [48, 57, 53, 48], [48, 55, 53, 48]])
        rh_pool = _scale_pitches("C_maj", 60, 74)
        beat = 0.0
        for bi, bar in enumerate(bars):
            notes.append({"midi": prog[bi], "beat": beat, "dur": 4.0, "hand": "L"})
            walk = _melody_walk(rng, rh_pool, bar, 0 if bi == len(bars) - 1 else (prog[bi] % 12))
            for m, d in walk:
                notes.append({"midi": m, "beat": beat, "dur": d, "hand": "R"})
                beat += d
        tips = "左手每小节第 1 拍稳住长音，右手流畅跟进。"

    else:
        # Stage 1–4 调性与织体视奏
        key_choices = {
            1: ["C_maj", "G_maj", "F_maj", "D_maj", "A_min"],
            2: ["G_maj", "F_maj", "D_maj", "A_maj", "Bb_maj", "Eb_maj"],
            3: ["C_maj", "G_maj", "F_maj", "D_maj", "A_min", "Bb_maj"],
            4: ["D_maj", "A_maj", "Bb_maj", "Eb_maj", "A_min", "G_maj"],
        }.get(stage, ["C_maj"])
        key_name = rng.choice(key_choices)
        clef, time_sig = "grand", "4/4"
        bpm = {1: 72, 2: 78, 3: 84, 4: 90}.get(stage, 76)
        num_bars = 8 if stage <= 2 else rng.choice([8, 10])
        rhythm_mode = "eighth" if stage == 1 else "dotted"
        bars = _rhythm_bars(rng, num_bars, 4, rhythm_mode)

        scale_lh = _scale_pitches(key_name, 43, 59)
        scale_lh_roots = _scale_pitches(key_name, 43, 52) or scale_lh
        scale_rh = _scale_pitches(key_name, 60, 79)
        tonic_pc = _SCALES[key_name][0]
        # 构造和声根音进行（I, IV, V, vi, ii）
        deg_offsets = [0, 3, 4, 0] if num_bars == 4 else [0, 5, 3, 4, 0, 1, 4, 0, 3, 0][:num_bars]
        texture = rng.choice(["alberti", "broken", "block", "counterpoint"] if stage >= 2 else ["alberti", "block"])
        beat = 0.0
        for bi, bar in enumerate(bars):
            deg = deg_offsets[bi % len(deg_offsets)]
            root_pc = _SCALES[key_name][deg % 7]
            third_pc = _SCALES[key_name][(deg + 2) % 7]
            fifth_pc = _SCALES[key_name][(deg + 4) % 7]
            # 根音限定在低音区 [43, 52]，并严格按调内三度/五度半音距离构和弦（避免小三和弦变大三或高位夹顶塌缩）
            root_cands = [p for p in scale_lh_roots if p % 12 == root_pc]
            r_note = root_cands[0] if root_cands else _nearest_in_scale(45 + (root_pc % 7), scale_lh_roots)
            t_note = r_note + ((third_pc - root_pc) % 12)
            f_note = r_note + ((fifth_pc - root_pc) % 12)
            if f_note > 59:
                r_note -= 12
                t_note -= 12
                f_note -= 12

            if bi == num_bars - 1:
                notes.append({"midi": r_note, "beat": beat, "dur": 4.0, "hand": "L"})
            elif texture == "alberti":
                for k, m in enumerate((r_note, f_note, t_note, f_note)):
                    notes.append({"midi": m, "beat": beat + k, "dur": 1.0, "hand": "L"})
            elif texture == "broken":
                notes.append({"midi": r_note, "beat": beat, "dur": 2.0, "hand": "L"})
                notes.append({"midi": f_note, "beat": beat + 2.0, "dur": 2.0, "hand": "L"})
            elif texture == "counterpoint":
                notes.append({"midi": r_note, "beat": beat, "dur": 2.0, "hand": "L"})
                notes.append({"midi": t_note, "beat": beat + 2.0, "dur": 2.0, "hand": "L"})
            else:
                notes.append({"midi": r_note, "beat": beat, "dur": 2.0, "hand": "L"})
                notes.append({"midi": f_note, "beat": beat + 2.0, "dur": 2.0, "hand": "L"})

            end_pc = tonic_pc if bi == num_bars - 1 else third_pc
            walk = _melody_walk(rng, scale_rh, bar, end_pc)
            right_beat = beat
            for m, d in walk:
                notes.append({"midi": m, "beat": right_beat, "dur": d, "hand": "R"})
                right_beat += d
            beat += 4.0

        tips = f"{_KEY_LABELS.get(key_name, 'C大调')} · {num_bars} 小节随机生成视奏，先扫调号再开弹。"

    return {
        "id": f"sr_{uid.replace('.', '_')}_{used_seed % 100000}",
        "title": f"视奏 · 随机新谱 ({_KEY_LABELS.get(key_name, 'C大调')})",
        "kind": "sight_reading",
        "clef": clef,
        "time_sig": time_sig,
        "target_bpm": bpm,
        "prep_sec": 30,
        "articulation": "normal",
        "tips": tips,
        "notes": notes,
        "seed": used_seed,
        "auto_generated": True,
    }


def generate_dynamic_theory_session(unit_id: str, weak_items: list[dict] | None = None, seed: int | None = None) -> dict:
    """动态随机生成乐理与练耳练习/小测题库（seed=None 时每次不重样）。"""
    from .music_stages import _STAGE1_4_CONCEPTS, get_unit_meta
    from .music_stage0 import _CONCEPT_CARDS

    uid = str(unit_id or "0.1")
    used_seed = _resolve_seed(seed)
    rng = random.Random(used_seed)
    stage = int(uid.split(".")[0]) if "." in uid and uid.split(".")[0].isdigit() else 0
    meta = get_unit_meta(uid)
    concepts = copy.deepcopy(_CONCEPT_CARDS.get(uid) or _STAGE1_4_CONCEPTS.get(uid) or [])

    drills: list[dict] = []
    quiz: list[dict] = []

    if stage == 0:
        if uid == "0.1":
            pool = [60, 62, 64, 65, 67, 69, 71, 72]
            for i, m in enumerate(rng.sample(pool, 6)):
                drills.append(_make_note_drill(i, m, is_core=True))
            for i in range(4):
                a, b = rng.choice(pool), rng.choice(pool)
                drills.append(_make_ear_direction(i, a, b))
            for i in range(2):
                beats = rng.choice([[0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 2.0], [0.0, 2.0, 3.0], [0.0, 1.0, 3.0]])
                drills.append(_make_ear_rhythm(i, beats, bpm=60))
            for i, m in enumerate(rng.sample(pool, 4)):
                quiz.append(_make_note_drill(10 + i, m, is_core=True))
            quiz.append(_make_ear_direction(10, *rng.sample(pool, 2)))
            quiz.append(_make_ear_rhythm(10, rng.choice([[0.0, 1.0, 2.0, 3.0], [0.0, 2.0, 3.0]]), bpm=60))
        elif uid == "0.2":
            pool = [60, 62, 64, 65, 67, 69, 71, 72, 74, 76, 79]
            for i, m in enumerate(rng.sample(pool, 6)):
                drills.append(_make_staff_drill(i, m, clef="treble"))
            for i in range(4):
                a = rng.choice(pool[:-3])
                b = a + rng.choice([1, 2, 4, 5, 7])
                drills.append(_make_ear_step_skip(i, a, b, mode="step_skip"))
            for i in range(2):
                beats = rng.choice([[0.0, 1.0, 1.5, 2.0, 3.0], [0.0, 0.5, 1.0, 2.0, 3.0], [0.0, 1.0, 2.0, 2.5, 3.0]])
                drills.append(_make_ear_rhythm(i, beats, bpm=66))
            for i, m in enumerate(rng.sample(pool, 4)):
                quiz.append(_make_staff_drill(10 + i, m, "treble"))
            quiz.append(_make_ear_step_skip(10, 62, rng.choice([64, 67]), mode="step_skip"))
            quiz.append(_make_ear_rhythm(10, [0.0, 1.0, 1.5, 2.0, 3.0], bpm=66))
        elif uid == "0.3":
            bass_pool = [48, 50, 52, 53, 55, 57, 59, 60]
            acc_pool = [61, 63, 66, 68, 70]
            for i, m in enumerate(rng.sample(bass_pool, 4)):
                drills.append(_make_staff_drill(i, m, clef="bass"))
            for i, m in enumerate(rng.sample(acc_pool, 3)):
                drills.append(_make_note_drill(20 + i, m, is_core=True))
            for i in range(4):
                a = rng.choice([60, 62, 64, 65, 67])
                b = a + rng.choice([1, 2])
                drills.append(_make_ear_step_skip(i, a, b, mode="half_whole"))
            for i in range(2):
                mel = [rng.choice([60, 62, 64, 65, 67]) for _ in range(3)]
                drills.append(_make_ear_melody(i, mel))
            quiz = [
                _make_staff_drill(10, rng.choice(bass_pool), "bass"),
                _make_staff_drill(11, rng.choice(bass_pool), "bass"),
                _make_staff_drill(12, rng.choice(acc_pool), "treble"),
                _make_ear_step_skip(10, 60, rng.choice([61, 62]), mode="half_whole"),
                _make_ear_melody(10, rng.sample([60, 62, 64, 67], 3)),
            ]
        else:  # 0.4
            grand_pool = [48, 53, 55, 60, 64, 67, 71, 72, 76]
            for i, m in enumerate(rng.sample(grand_pool, 4)):
                drills.append(_make_staff_drill(i, m, clef="bass" if m < 60 else "treble"))
            chords = [("C 大三和弦 (C-E-G)", [60, 64, 67]), ("G 大三和弦 (G-B-D)", [67, 71, 74]), ("F 大三和弦 (F-A-C)", [65, 69, 72])]
            for i, (lbl, ms) in enumerate(rng.sample(chords, 2)):
                drills.append(_make_chord_drill(i, lbl, ms))
            for i in range(3):
                a = rng.choice([60, 62, 64, 65])
                b = a + rng.choice([2, 4, 7])
                drills.append(_make_ear_interval(i, a, b))
            for i in range(2):
                drills.append(_make_ear_melody(i, rng.sample([60, 62, 64, 65, 67], 4)))
            quiz = [
                _make_staff_drill(10, rng.choice([48, 53, 55]), "bass"),
                _make_staff_drill(11, rng.choice([71, 72, 74, 76]), "treble"),
                _make_chord_drill(10, *rng.choice(chords)),
                _make_ear_interval(10, 60, rng.choice([64, 67])),
                _make_ear_melody(10, rng.sample([60, 62, 64, 67], 4)),
            ]
    else:
        # Stage 1–4 动态随机题库
        from .music_stages import _make_ear_choice

        staff_pool = [48, 50, 51, 53, 54, 55, 58, 60, 61, 63, 64, 66, 67, 68, 70, 72, 74, 75, 76]
        for i, m in enumerate(rng.sample(staff_pool, 4)):
            drills.append(_make_staff_drill(i, m, clef="bass" if m < 60 else "treble"))

        chord_bank = {
            1: [("C 大三和弦", [60, 64, 67]), ("G 大三和弦", [67, 71, 74]), ("F 大三和弦", [65, 69, 72]), ("A 小三和弦", [57, 60, 64]), ("D 大三和弦", [62, 66, 69])],
            2: [("C 大三第一转位 (E-G-C)", [64, 67, 72]), ("C 大三第二转位 (G-C-E)", [67, 72, 76]), ("Bb 大三和弦", [58, 62, 65]), ("Eb 大三和弦", [63, 67, 70]), ("A 大三和弦", [57, 61, 64])],
            3: [("G7 属七和弦", [55, 59, 62, 65]), ("C7 属七和弦", [60, 64, 67, 70]), ("D7 属七和弦", [62, 66, 69, 72])],
            4: [("Dm7 二级七和弦", [62, 65, 69, 72]), ("D7 副属和弦 V7/V", [62, 66, 69, 72]), ("Am 六级和弦", [57, 60, 64]), ("G7 属七和弦", [55, 59, 62, 65])],
        }.get(stage, [("C 大三和弦", [60, 64, 67])])
        for i, (lbl, ms) in enumerate(rng.sample(chord_bank, min(2, len(chord_bank)))):
            drills.append(_make_chord_drill(i, lbl, ms))

        # 按阶段过滤并动态随机化练耳选择题（避免低阶超纲或答案写死）
        cadence_pool = [
            ([[60, 64, 67], [67, 71, 74], [60, 64, 67]], "authentic"),
            ([[60, 64, 67], [65, 69, 72], [60, 64, 67]], "plagal"),
            ([[60, 64, 67], [65, 69, 72], [67, 71, 74]], "half"),
        ]
        cad_chords, cad_ans = rng.choice(cadence_pool)
        color_pool = [
            ([[60, 64, 67]], "maj"),
            ([[57, 60, 64]], "min"),
            ([[59, 62, 65]], "dim"),
            ([[55, 59, 62, 65]], "dom7"),
        ]
        col_chords, col_ans = rng.choice(color_pool)
        ear_bank = [
            _make_ear_choice(0, "听辨三和弦性质", "大三明朗 vs 小三柔和", [[60, 64, 67]], "maj", [{"value": "maj", "label": "大三和弦"}, {"value": "min", "label": "小三和弦"}]),
            _make_ear_choice(1, "听辨三和弦性质", "注意三音位置", [[57, 60, 64]], "min", [{"value": "maj", "label": "大三和弦"}, {"value": "min", "label": "小三和弦"}]),
        ]
        if stage >= 2:
            ear_bank.append(
                _make_ear_choice(2, "听辨终止式走向", "V→I 完满 vs IV→I 变格 vs →V 半终止", cad_chords, cad_ans,
                                 [{"value": "authentic", "label": "正格终止 (V→I)"}, {"value": "half", "label": "半终止 (→V)"}, {"value": "plagal", "label": "变格终止 (IV→I)"}])
            )
        if stage >= 3:
            ear_bank.append(
                _make_ear_choice(3, "听辨四类常见和弦色彩", "注意属七的解决张力", col_chords, col_ans,
                                 [{"value": "maj", "label": "大三"}, {"value": "min", "label": "小三"}, {"value": "dim", "label": "减三"}, {"value": "dom7", "label": "属七 (V7)"}])
            )
        drills.extend(rng.sample(ear_bank, min(2, len(ear_bank))))
        mel_len = 4 if stage <= 2 else 5
        mel_pool = [60, 62, 64, 65, 67, 69, 71, 72]
        drills.append(_make_ear_melody(0, [rng.choice(mel_pool) for _ in range(mel_len)]))
        if stage == 2:
            drills.append(_make_ear_rhythm(0, rng.choice([[0.0, 1.5, 2.0, 3.0], [0.0, 0.5, 1.5, 2.0, 3.0]]), bpm=76))

        quiz_ear = dict(rng.choice(ear_bank))
        quiz_ear["id"] = f"{quiz_ear.get('id', 'ear')}_q10"
        quiz = [
            _make_staff_drill(10, rng.choice([48, 51, 54, 58]), "bass"),
            _make_staff_drill(11, rng.choice([66, 68, 70, 75]), "treble"),
            _make_chord_drill(10, *rng.choice(chord_bank)),
            quiz_ear,
            _make_ear_melody(10, [rng.choice(mel_pool) for _ in range(mel_len)]),
        ]

    warmup = []
    for idx, wk in enumerate((weak_items or [])[:3]):
        d = _weak_to_drill(wk, idx)
        if d is not None:
            warmup.append(d)

    return {
        "unit_id": uid,
        "title": f"Unit {uid} · {meta['title']}",
        "concept_cards": concepts,
        "drills": warmup + drills,
        "quiz": quiz,
        "seed": used_seed,
        "auto_generated_phases": ["drills", "quiz"],
    }
