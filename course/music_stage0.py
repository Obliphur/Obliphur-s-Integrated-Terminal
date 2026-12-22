# -*- coding: utf-8 -*-
"""音乐素养 Stage 0（启蒙坐标）课程包：Units 0.1–0.4 与结业大考（乐理与练耳 + 演奏与视奏）。"""

from __future__ import annotations

import copy
import random

NOTE_NAMES_SHARP = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
ACCIDENTAL_DISPLAY = {
    60: "C4", 61: "C#4", 62: "D4", 63: "Eb4", 64: "E4", 65: "F4",
    66: "F#4", 67: "G4", 68: "Ab4", 69: "A4", 70: "Bb4", 71: "B4", 72: "C5",
    48: "C3", 50: "D3", 52: "E3", 53: "F3", 54: "F#3", 55: "G3",
    57: "A3", 58: "Bb3", 59: "B3", 74: "D5", 76: "E5", 77: "F5", 79: "G5",
}


def midi_to_name(midi: int) -> str:
    if midi in ACCIDENTAL_DISPLAY:
        return ACCIDENTAL_DISPLAY[midi]
    octave = (midi // 12) - 1
    return f"{NOTE_NAMES_SHARP[midi % 12]}{octave}"


STAGE0_UNITS = [
    {
        "id": "0.1",
        "title": "琴键坐标与节拍感",
        "summary": "黑键 2/3 分组定位 C 与 F、中央 C、全/二/四分音符，单手五指位 60 BPM 稳拍落键。",
        "target_bpm": 60,
        "skills": ["keyboard_landmarks", "basic_rhythm", "five_finger_touch"],
    },
    {
        "id": "0.2",
        "title": "高音谱号与八分音符",
        "summary": "锚点记忆高音谱表 C4/G4/C5、4/4 与 3/4 拍号、八分音符，右手旋律视奏与连断奏区分。",
        "target_bpm": 66,
        "skills": ["treble_reading", "eighth_notes", "legato_staccato"],
    },
    {
        "id": "0.3",
        "title": "低音谱号、大谱表与升降号",
        "summary": "低音谱号 F3/C4/C3 锚点、大谱表上下切换、全半音与升降号、左右手单手 C 大调音阶。",
        "target_bpm": 66,
        "skills": ["bass_reading", "accidentals", "c_major_scale"],
    },
    {
        "id": "0.4",
        "title": "初次双手配合与和弦入门",
        "summary": "二到五度音程与大小三和弦、左手长音托底 + 右手旋律同时配合，Stage 0 入门双手乐段。",
        "target_bpm": 72,
        "skills": ["intervals_triads", "two_hand_coordination", "grand_staff_sight"],
    },
]

STAGE0_EXAM = {
    "id": "0.exam",
    "title": "Stage 0 结业大考",
    "summary": "大谱表与升降号闪测 20 题 + 节奏/旋律听弹 + C 大调音阶 + 双手视奏与代表乐段。",
    "target_bpm": 70,
    "skills": ["stage0_mastery"],
}

_CONCEPT_CARDS = {
    "0.1": [
        {
            "title": "黑键 2+3 坐标法",
            "body": "钢琴黑键永远按「2 颗一组、3 颗一组」交替排列。2 颗黑键左边紧邻的白键就是 C（中央 C4 在键盘正中），3 颗黑键左边紧邻的白键就是 F。",
        },
        {
            "title": "全、二、四分音符时值",
            "body": "以四分音符为 1 拍：四分音符占 1 拍、二分音符占 2 拍、全音符占 4 拍。弹奏时按满对应拍数再抬指，不要提前松开也不要把前一个音压粘到下一个音上。",
        },
    ],
    "0.2": [
        {
            "title": "高音谱号三锚点（C4 · G4 · C5）",
            "body": "不用背「下加一线是 Do」的慢口诀：直接记住三个地标——下加一线是中央 C4，第二线（高音谱号圈中心）是 G4，第三间是高音 C5，其余音按相邻线间推算。",
        },
        {
            "title": "八分音符与连奏/断奏",
            "body": "八分音符占半拍（0.5 拍），一拍均分两下（1 & 2 &）。连奏（Legato）要求前一音在后一音落键瞬间才松开；断奏（Staccato）要求触键后干脆弹起，时值约占一半。",
        },
    ],
    "0.3": [
        {
            "title": "低音谱号三锚点（C3 · F3 · C4）",
            "body": "低音谱号两点夹住的第四线是 F3，第二间是低音 C3，上加一线同样是中央 C4。高音谱表与低音谱表用大括号连起来，就是钢琴用的大谱表。",
        },
        {
            "title": "全音、半音与升降号",
            "body": "相邻两键（含黑键）之间是半音，隔一键是全音。升号（#）向右移半音，降号（b）向左移半音。C 大调音阶满足「全-全-半-全-全-全-半」结构。",
        },
    ],
    "0.4": [
        {
            "title": "二到五度音程与大小三和弦",
            "body": "常见音程：小二度（1半音）、大二度（2）、小三度（3）、大三度（4）、纯四度（5）、纯五度（7）。大三和弦根音到三音是大三度（如 C–E–G、F–A–C、G–B–D）；小三和弦根音到三音是小三度（如 A–C–E、C–Eb–G），色彩更柔和内敛。",
        },
        {
            "title": "极简双手同时配合",
            "body": "双手入门的关键是「左手稳住长音骨架，右手走旋律」。先把左手二分/全音符的落点对齐小节第一拍，再把右手旋律挂上去，注意声部平衡。",
        },
    ],
}


def _make_note_drill(idx: int, midi: int, is_core: bool = True) -> dict:
    name = midi_to_name(midi)
    return {
        "id": f"d_name_{idx}_{midi}",
        "kind": "note_name_to_key",
        "clef": "treble" if midi >= 60 else "bass",
        "prompt": f"请在琴键上按下 {name}",
        "hint": "白键按 C-D-E-F-G-A-B 顺序定位，# 向右半音、b 向左半音",
        "target": {"midis": [midi], "allow_any_octave": False},
        "is_core_staff": is_core,
    }


def _make_staff_drill(idx: int, midi: int, clef: str = "treble", is_core: bool = True) -> dict:
    return {
        "id": f"d_staff_{idx}_{clef}_{midi}",
        "kind": "staff_to_key",
        "clef": clef,
        "prompt": "看五线谱，在琴键上按下对应音高",
        "hint": "先找锚点（C4 / G4 / C5 / F3 / C3）再推算相邻线间",
        "target": {"midis": [midi]},
        "is_core_staff": is_core,
    }


def _make_chord_drill(idx: int, label: str, midis: list[int]) -> dict:
    return {
        "id": f"d_chord_{idx}",
        "kind": "chord_to_keys",
        "clef": "treble",
        "prompt": f"请同时按下 {label}",
        "hint": "三音同时按下或快速琶音确认（原位三和弦）",
        "target": {"midis": list(midis)},
        "is_core_staff": True,
    }


def _make_ear_direction(idx: int, a: int, b: int) -> dict:
    ans = "up" if b > a else ("down" if b < a else "same")
    return {
        "id": f"d_edir_{idx}_{a}_{b}",
        "kind": "ear_direction",
        "prompt": "听两音走向：第二个音比第一个音？",
        "hint": "集中听音高变化趋势",
        "target": {
            "play": [a, b],
            "answer": ans,
            "choices": [
                {"value": "up", "label": "上行（更高）"},
                {"value": "down", "label": "下行（更低）"},
                {"value": "same", "label": "同音（不变）"},
            ],
        },
        "is_core_staff": False,
    }


def _make_ear_step_skip(idx: int, a: int, b: int, mode: str = "step_skip") -> dict:
    diff = abs(b - a)
    if mode == "half_whole":
        ans = "half" if diff == 1 else "whole"
        choices = [
            {"value": "half", "label": "半音（紧邻）"},
            {"value": "whole", "label": "全音（隔一键）"},
        ]
        prompt = "听辨这两个音是半音还是全音？"
    else:
        ans = "step" if diff <= 2 else "skip"
        choices = [
            {"value": "step", "label": "级进（挨着走）"},
            {"value": "skip", "label": "跳进（跨着跳）"},
        ]
        prompt = "听辨这两个音是级进还是跳进？"
    return {
        "id": f"d_ess_{idx}_{a}_{b}",
        "kind": "ear_step_skip",
        "prompt": prompt,
        "hint": "免费重听 1 次以内可拿满分流畅度",
        "target": {"play": [a, b], "answer": ans, "choices": choices},
        "is_core_staff": False,
    }


def _make_ear_rhythm(idx: int, beats: list[float], bpm: int = 66) -> dict:
    return {
        "id": f"d_rhy_{idx}",
        "kind": "ear_rhythm_tap",
        "prompt": "听完示范节奏后，在任意琴键上按相同节奏敲回",
        "hint": "先在心里跟着节拍器默数 1-2-3-4",
        "target": {"beats": list(beats), "bpm": bpm},
        "is_core_staff": False,
    }


def _make_ear_interval(idx: int, a: int, b: int) -> dict:
    diff = abs(b - a)
    label_map = {
        1: ("m2", "小二度（1半音，紧凑摩擦）"),
        2: ("M2", "大二度（2半音，相邻全音）"),
        3: ("m3", "小三度（3半音，柔和内敛）"),
        4: ("M3", "大三度（4半音，明亮三和弦底）"),
        5: ("P4", "纯四度（5半音，开阔挺拔）"),
        7: ("P5", "纯五度（7半音，空旷稳定）"),
    }
    ans = label_map.get(diff, ("M2", ""))[0]
    choices = [
        {"value": k, "label": lbl}
        for k, lbl in label_map.values()
        if diff in (2, 4, 7) and k in ("M2", "M3", "P5") or diff in (1, 3, 5)
    ]
    if diff in (2, 4, 7):
        choices = [{"value": k, "label": label_map[v][1]} for v, k in ((2, "M2"), (4, "M3"), (7, "P5"))]
    else:
        choices = [{"value": k, "label": label_map[v][1]} for v, k in ((1, "m2"), (3, "m3"), (5, "P4"))]
    return {
        "id": f"d_int_{idx}_{a}_{b}",
        "kind": "ear_interval",
        "prompt": "听辨这两个音构成的音程性质",
        "hint": "结合半音跨度与协和度判断",
        "target": {
            "play": [a, b],
            "answer": ans,
            "choices": choices,
        },
        "is_core_staff": False,
    }


def _make_ear_melody(idx: int, midis: list[int]) -> dict:
    return {
        "id": f"d_mel_{idx}",
        "kind": "ear_melody_playback",
        "prompt": f"听完这段 {len(midis)} 音短旋律后，直接在琴键上弹出来",
        "hint": f"起始音提示：{midi_to_name(midis[0])}",
        "target": {"play": list(midis)},
        "is_core_staff": False,
    }


def _weak_to_drill(wk: dict, idx: int) -> dict | None:
    kind = str(wk.get("kind") or "")
    tgt = wk.get("target") or {}
    if not kind or not isinstance(tgt, dict):
        return None
    base = {
        "id": f"d_wk_{idx}_{wk.get('id', '')}",
        "kind": kind,
        "prompt": f"[错题巩固] {wk.get('prompt') or '请完成目标练习'}",
        "hint": "来自你最近的错题记录",
        "target": copy.deepcopy(tgt),
        "weak_item_id": wk.get("id"),
    }
    midis = tgt.get("midis") or []
    if kind in ("note_name_to_key", "staff_to_key") and midis:
        base["clef"] = "bass" if int(midis[0]) < 60 else "treble"
        base["is_core_staff"] = True
        return base
    if kind == "chord_to_keys" and midis:
        base["clef"] = "bass" if int(midis[0]) < 60 else "treble"
        base["is_core_staff"] = True
        return base
    if kind in ("rhythm_tap", "ear_rhythm_tap") and tgt.get("beats"):
        base["bpm"] = int(tgt.get("bpm") or 60)
        base["is_core_staff"] = False
        return base
    if kind == "ear_melody_playback" and tgt.get("play"):
        base["is_core_staff"] = False
        return base
    if kind in (
        "ear_direction", "ear_step_skip", "ear_interval",
        "ear_interval_choice", "ear_chord_choice", "ear_choice", "choice",
    ) and (tgt.get("answer") is not None):
        base["is_core_staff"] = False
        if tgt.get("options"):
            base["options"] = list(tgt["options"])
        return base
    return None


def generate_theory_session(unit_id: str, weak_items: list[dict] | None = None, seed: int | None = None) -> dict:
    rng = random.Random(seed if seed is not None else 42)
    unit = next((u for u in STAGE0_UNITS if u["id"] == unit_id), STAGE0_UNITS[0])
    uid = unit["id"]
    drills: list[dict] = []

    if uid == "0.1":
        pool = [60, 62, 64, 65, 67, 69, 71, 72]
        for i, m in enumerate(rng.sample(pool, 6)):
            drills.append(_make_note_drill(i, m, is_core=True))
        for i, (a, b) in enumerate([(60, 64), (67, 62), (65, 65), (62, 69)]):
            drills.append(_make_ear_direction(i, a, b))
        drills.append(_make_ear_rhythm(0, [0.0, 1.0, 2.0, 3.0], bpm=60))
        drills.append(_make_ear_rhythm(1, [0.0, 1.0, 2.0], bpm=60))
        quiz = [
            _make_note_drill(10, 60),
            _make_note_drill(11, 65),
            _make_note_drill(12, 67),
            _make_note_drill(13, 71),
            _make_ear_direction(10, 64, 60),
            _make_ear_rhythm(10, [0.0, 2.0, 3.0], bpm=60),
        ]
    elif uid == "0.2":
        pool = [60, 62, 64, 65, 67, 69, 71, 72, 74, 76, 79]
        for i, m in enumerate(rng.sample(pool, 6)):
            drills.append(_make_staff_drill(i, m, clef="treble"))
        for i, (a, b) in enumerate([(60, 62), (60, 67), (64, 65), (62, 69)]):
            drills.append(_make_ear_step_skip(i, a, b, mode="step_skip"))
        drills.append(_make_ear_rhythm(0, [0.0, 1.0, 1.5, 2.0, 3.0], bpm=66))
        drills.append(_make_ear_rhythm(1, [0.0, 0.5, 1.0, 2.0, 2.5, 3.0], bpm=66))
        quiz = [
            _make_staff_drill(10, 60, "treble"),
            _make_staff_drill(11, 67, "treble"),
            _make_staff_drill(12, 72, "treble"),
            _make_staff_drill(13, 76, "treble"),
            _make_ear_step_skip(10, 64, 69, mode="step_skip"),
            _make_ear_rhythm(10, [0.0, 1.0, 1.5, 2.0, 3.0], bpm=66),
        ]
    elif uid == "0.3":
        bass_pool = [48, 50, 52, 53, 55, 57, 59, 60]
        acc_pool = [61, 63, 66, 68, 70]
        for i, m in enumerate(rng.sample(bass_pool, 4)):
            drills.append(_make_staff_drill(i, m, clef="bass"))
        for i, m in enumerate(rng.sample(acc_pool, 3)):
            drills.append(_make_note_drill(20 + i, m, is_core=True))
        for i, (a, b) in enumerate([(60, 61), (60, 62), (64, 65), (65, 67)]):
            drills.append(_make_ear_step_skip(i, a, b, mode="half_whole"))
        drills.append(_make_ear_melody(0, [60, 62, 64]))
        drills.append(_make_ear_melody(1, [67, 65, 64]))
        quiz = [
            _make_staff_drill(10, 48, "bass"),
            _make_staff_drill(11, 53, "bass"),
            _make_staff_drill(12, 66, "treble"),
            _make_staff_drill(13, 70, "treble"),
            _make_ear_step_skip(10, 60, 61, mode="half_whole"),
            _make_ear_melody(10, [60, 64, 62]),
        ]
    else:  # 0.4
        grand_pool = [48, 53, 55, 60, 64, 67, 71, 72, 76]
        for i, m in enumerate(rng.sample(grand_pool, 4)):
            drills.append(_make_staff_drill(i, m, clef="bass" if m < 60 else "treble"))
        drills.append(_make_chord_drill(0, "C 大三和弦 (C-E-G)", [60, 64, 67]))
        drills.append(_make_chord_drill(1, "A 小三和弦 (A-C-E)", [57, 60, 64]))
        drills.append(_make_chord_drill(2, "G 大三和弦 (G-B-D)", [67, 71, 74]))
        for i, (a, b) in enumerate([(60, 67), (60, 64), (60, 63), (60, 65), (60, 62)]):
            drills.append(_make_ear_interval(i, a, b))
        drills.append(_make_ear_melody(0, [60, 62, 64, 67]))
        drills.append(_make_ear_melody(1, [67, 64, 62, 60]))
        quiz = [
            _make_staff_drill(10, 55, "bass"),
            _make_staff_drill(11, 74, "treble"),
            _make_chord_drill(10, "C 大三和弦 (C-E-G)", [60, 64, 67]),
            _make_chord_drill(11, "A 小三和弦 (A-C-E)", [57, 60, 64]),
            _make_ear_interval(10, 60, 63),
            _make_ear_interval(11, 60, 65),
            _make_ear_melody(10, [60, 64, 67, 64]),
        ]

    warmup = []
    for idx, wk in enumerate((weak_items or [])[:3]):
        d = _weak_to_drill(wk, idx)
        if d is not None:
            warmup.append(d)

    return {
        "unit_id": uid,
        "title": f"Unit {uid} · {unit['title']}",
        "concept_cards": copy.deepcopy(_CONCEPT_CARDS[uid]),
        "drills": warmup + drills,
        "quiz": quiz,
    }


def _seq(notes_spec: list[tuple[int, float, float, str, int | None]]) -> list[dict]:
    return [
        {"midi": m, "beat": float(b), "dur": float(d), "hand": h, "finger": f}
        for (m, b, d, h, f) in notes_spec
    ]


def generate_performance_session(unit_id: str, seed: int | None = None) -> dict:
    _ = seed
    unit = next((u for u in STAGE0_UNITS if u["id"] == unit_id), STAGE0_UNITS[0])
    uid = unit["id"]

    if uid == "0.1":
        exercises = [
            {
                "id": "p01_warmup",
                "title": "热身 · 右手 C 五指位落键",
                "kind": "warmup",
                "clef": "treble",
                "time_sig": "4/4",
                "target_bpm": 60,
                "prep_sec": 10,
                "articulation": "normal",
                "tips": "右手 1–5 指轻放 C4–G4，四分音符每拍干脆落键、前音不粘连。",
                "notes": _seq([
                    (60, 0, 1, "R", 1), (62, 1, 1, "R", 2), (64, 2, 1, "R", 3), (65, 3, 1, "R", 4),
                    (67, 4, 1, "R", 5), (65, 5, 1, "R", 4), (64, 6, 1, "R", 3), (62, 7, 1, "R", 2),
                    (60, 8, 4, "R", 1),
                ]),
            },
            {
                "id": "p01_sr",
                "title": "视奏 · 4 小节单手模进",
                "kind": "sight_reading",
                "clef": "treble",
                "time_sig": "4/4",
                "target_bpm": 60,
                "prep_sec": 30,
                "articulation": "normal",
                "tips": "30 秒看清音高与时值；开弹后错音不停车，稳稳跟住拍子。",
                "notes": _seq([
                    (60, 0, 1, "R", 1), (64, 1, 1, "R", 3), (67, 2, 2, "R", 5),
                    (65, 4, 1, "R", 4), (64, 5, 1, "R", 3), (62, 6, 2, "R", 2),
                    (64, 8, 1, "R", 3), (62, 9, 1, "R", 2), (60, 10, 2, "R", 1),
                    (62, 12, 2, "R", 2), (60, 14, 2, "R", 1),
                ]),
            },
            {
                "id": "p01_rep",
                "title": "乐段 · 启蒙小步行",
                "kind": "repertoire",
                "clef": "treble",
                "time_sig": "4/4",
                "target_bpm": 64,
                "prep_sec": 15,
                "articulation": "normal",
                "tips": "注意第 2、4 小节二分音符要按满两拍再抬手。",
                "notes": _seq([
                    (60, 0, 1, "R", 1), (62, 1, 1, "R", 2), (64, 2, 1, "R", 3), (60, 3, 1, "R", 1),
                    (64, 4, 1, "R", 3), (65, 5, 1, "R", 4), (67, 6, 2, "R", 5),
                    (67, 8, 1, "R", 5), (65, 9, 1, "R", 4), (64, 10, 1, "R", 3), (62, 11, 1, "R", 2),
                    (60, 12, 2, "R", 1), (60, 14, 2, "R", 1),
                ]),
            },
        ]
    elif uid == "0.2":
        exercises = [
            {
                "id": "p02_warmup",
                "title": "热身 · 连奏与断奏对比",
                "kind": "warmup",
                "clef": "treble",
                "time_sig": "4/4",
                "target_bpm": 64,
                "prep_sec": 10,
                "articulation": "legato_staccato",
                "tips": "前两小节连奏（按满时值平滑过渡），后两小节断奏（干脆短促）。",
                "notes": _seq([
                    (60, 0, 1, "R", 1), (62, 1, 1, "R", 2), (64, 2, 1, "R", 3), (65, 3, 1, "R", 4),
                    (67, 4, 2, "R", 5), (64, 6, 2, "R", 3),
                    (67, 8, 1, "R", 5), (65, 9, 1, "R", 4), (64, 10, 1, "R", 3), (62, 11, 1, "R", 2),
                    (60, 12, 2, "R", 1), (60, 14, 2, "R", 1),
                ]),
            },
            {
                "id": "p02_sr",
                "title": "视奏 · 高音谱表八分音符旋律",
                "kind": "sight_reading",
                "clef": "treble",
                "time_sig": "4/4",
                "target_bpm": 66,
                "prep_sec": 30,
                "articulation": "normal",
                "tips": "遇到八分音符均匀分成半拍，别抢拍。",
                "notes": _seq([
                    (64, 0, 1, "R", 3), (67, 1, 0.5, "R", 5), (65, 1.5, 0.5, "R", 4), (64, 2, 1, "R", 3), (62, 3, 1, "R", 2),
                    (60, 4, 1, "R", 1), (62, 5, 0.5, "R", 2), (64, 5.5, 0.5, "R", 3), (65, 6, 2, "R", 4),
                    (67, 8, 1, "R", 5), (69, 9, 0.5, "R", 4), (67, 9.5, 0.5, "R", 3), (65, 10, 1, "R", 2), (64, 11, 1, "R", 1),
                    (62, 12, 2, "R", 2), (60, 14, 2, "R", 1),
                ]),
            },
            {
                "id": "p02_rep",
                "title": "乐段 · 晨光圆舞曲片段 (3/4)",
                "kind": "repertoire",
                "clef": "treble",
                "time_sig": "3/4",
                "target_bpm": 68,
                "prep_sec": 15,
                "articulation": "normal",
                "tips": "3/4 拍每小节 3 拍，第 1 拍略重、2-3 拍轻巧流动。",
                "notes": _seq([
                    (67, 0, 1, "R", 5), (64, 1, 1, "R", 3), (60, 2, 1, "R", 1),
                    (62, 3, 1, "R", 2), (64, 4, 1, "R", 3), (65, 5, 1, "R", 4),
                    (67, 6, 2, "R", 5), (64, 8, 1, "R", 3),
                    (65, 9, 1, "R", 4), (62, 10, 1, "R", 2), (60, 11, 1, "R", 1),
                ]),
            },
        ]
    elif uid == "0.3":
        exercises = [
            {
                "id": "p03_warmup",
                "title": "热身 · 右手 C 大调单手音阶（一八度）",
                "kind": "warmup",
                "clef": "treble",
                "time_sig": "4/4",
                "target_bpm": 60,
                "prep_sec": 15,
                "articulation": "normal",
                "tips": "右手 1-2-3 穿指 1-2-3-4-5 上行再下行，穿指时手腕平稳不甩手。",
                "notes": _seq([
                    (60, 0, 1, "R", 1), (62, 1, 1, "R", 2), (64, 2, 1, "R", 3), (65, 3, 1, "R", 1),
                    (67, 4, 1, "R", 2), (69, 5, 1, "R", 3), (71, 6, 1, "R", 4), (72, 7, 1, "R", 5),
                    (71, 8, 1, "R", 4), (69, 9, 1, "R", 3), (67, 10, 1, "R", 2), (65, 11, 1, "R", 1),
                    (64, 12, 1, "R", 3), (62, 13, 1, "R", 2), (60, 14, 2, "R", 1),
                ]),
            },
            {
                "id": "p03_lh_scale",
                "title": "热身 · 左手 C 大调单手音阶（一八度）",
                "kind": "warmup",
                "clef": "bass",
                "time_sig": "4/4",
                "target_bpm": 60,
                "prep_sec": 15,
                "articulation": "normal",
                "tips": "左手 5-4-3-2-1 跨指 3-2-1 上行再原路下行，手腕水平移动不塌指。",
                "notes": _seq([
                    (48, 0, 1, "L", 5), (50, 1, 1, "L", 4), (52, 2, 1, "L", 3), (53, 3, 1, "L", 2),
                    (55, 4, 1, "L", 1), (57, 5, 1, "L", 3), (59, 6, 1, "L", 2), (60, 7, 1, "L", 1),
                    (59, 8, 1, "L", 2), (57, 9, 1, "L", 3), (55, 10, 1, "L", 1), (53, 11, 1, "L", 2),
                    (52, 12, 1, "L", 3), (50, 13, 1, "L", 4), (48, 14, 2, "L", 5),
                ]),
            },
            {
                "id": "p03_sr",
                "title": "视奏 · 低音谱号独立旋律",
                "kind": "sight_reading",
                "clef": "bass",
                "time_sig": "4/4",
                "target_bpm": 64,
                "prep_sec": 30,
                "articulation": "normal",
                "tips": "盯住低音谱号锚点 C3 和 F3，左手独立保持稳拍。",
                "notes": _seq([
                    (48, 0, 1, "L", 5), (52, 1, 1, "L", 3), (55, 2, 2, "L", 1),
                    (53, 4, 1, "L", 2), (52, 5, 1, "L", 3), (50, 6, 2, "L", 4),
                    (55, 8, 1, "L", 1), (53, 9, 1, "L", 2), (52, 10, 1, "L", 3), (50, 11, 1, "L", 4),
                    (48, 12, 4, "L", 5),
                ]),
            },
            {
                "id": "p03_rep",
                "title": "乐段 · 双手交替对话",
                "kind": "repertoire",
                "clef": "grand",
                "time_sig": "4/4",
                "target_bpm": 66,
                "prep_sec": 15,
                "articulation": "normal",
                "tips": "第 1、3 小节右手唱，第 2、4 小节左手接，换手时节拍不能掉。",
                "notes": _seq([
                    (60, 0, 1, "R", 1), (64, 1, 1, "R", 3), (67, 2, 2, "R", 5),
                    (55, 4, 1, "L", 1), (53, 5, 1, "L", 2), (52, 6, 2, "L", 3),
                    (65, 8, 1, "R", 4), (64, 9, 1, "R", 3), (62, 10, 2, "R", 2),
                    (50, 12, 1, "L", 4), (55, 13, 1, "L", 1), (48, 14, 2, "L", 5),
                ]),
            },
        ]
    else:  # 0.4
        exercises = [
            {
                "id": "p04_warmup",
                "title": "热身 · 左手和弦骨架 + 右手五指",
                "kind": "warmup",
                "clef": "grand",
                "time_sig": "4/4",
                "target_bpm": 68,
                "prep_sec": 15,
                "articulation": "normal",
                "tips": "左手每小节第 1 拍稳稳按住二分/全音符，右手流畅走完旋律。",
                "notes": _seq([
                    (48, 0, 4, "L", 5), (60, 0, 1, "R", 1), (62, 1, 1, "R", 2), (64, 2, 1, "R", 3), (67, 3, 1, "R", 5),
                    (55, 4, 4, "L", 1), (65, 4, 1, "R", 4), (64, 5, 1, "R", 3), (62, 6, 2, "R", 2),
                    (48, 8, 4, "L", 5), (60, 8, 4, "R", 1),
                ]),
            },
            {
                "id": "p04_sr",
                "title": "视奏 · 4 小节双手同时配合",
                "kind": "sight_reading",
                "clef": "grand",
                "time_sig": "4/4",
                "target_bpm": 68,
                "prep_sec": 30,
                "articulation": "normal",
                "tips": "眼睛同时扫上下两行每小节第 1 拍对齐点，遇到错音继续稳拍往下走。",
                "notes": _seq([
                    (48, 0, 4, "L", 5), (64, 0, 1, "R", 3), (67, 1, 1, "R", 5), (65, 2, 1, "R", 4), (64, 3, 1, "R", 3),
                    (55, 4, 4, "L", 1), (62, 4, 1, "R", 2), (64, 5, 1, "R", 3), (65, 6, 2, "R", 4),
                    (53, 8, 4, "L", 2), (69, 8, 1, "R", 5), (67, 9, 1, "R", 4), (65, 10, 1, "R", 3), (64, 11, 1, "R", 2),
                    (48, 12, 4, "L", 5), (62, 12, 2, "R", 2), (60, 14, 2, "R", 1),
                ]),
            },
            {
                "id": "p04_rep",
                "title": "代表乐段 · 欢乐颂双手启蒙版",
                "kind": "repertoire",
                "clef": "grand",
                "time_sig": "4/4",
                "target_bpm": 72,
                "prep_sec": 20,
                "articulation": "normal",
                "tips": "Stage 0 结业代表作：右手旋律歌唱感突出，左手托底保持均匀柔和。",
                "notes": _seq([
                    (48, 0, 4, "L", 5), (64, 0, 1, "R", 3), (64, 1, 1, "R", 3), (65, 2, 1, "R", 4), (67, 3, 1, "R", 5),
                    (55, 4, 4, "L", 1), (67, 4, 1, "R", 5), (65, 5, 1, "R", 4), (64, 6, 1, "R", 3), (62, 7, 1, "R", 2),
                    (48, 8, 4, "L", 5), (60, 8, 1, "R", 1), (60, 9, 1, "R", 1), (62, 10, 1, "R", 2), (64, 11, 1, "R", 3),
                    (55, 12, 4, "L", 1), (64, 12, 1.5, "R", 3), (62, 13.5, 0.5, "R", 2), (62, 14, 2, "R", 2),
                    (48, 16, 4, "L", 5), (64, 16, 1, "R", 3), (64, 17, 1, "R", 3), (65, 18, 1, "R", 4), (67, 19, 1, "R", 5),
                    (55, 20, 4, "L", 1), (67, 20, 1, "R", 5), (65, 21, 1, "R", 4), (64, 22, 1, "R", 3), (62, 23, 1, "R", 2),
                    (48, 24, 2, "L", 5), (60, 24, 1, "R", 1), (60, 25, 1, "R", 1), (55, 26, 2, "L", 1), (62, 26, 1, "R", 2), (64, 27, 1, "R", 3),
                    (48, 28, 4, "L", 5), (62, 28, 1.5, "R", 2), (60, 29.5, 0.5, "R", 1), (60, 30, 2, "R", 1),
                ]),
            },
        ]

    return {
        "unit_id": uid,
        "title": f"Unit {uid} · {unit['title']}",
        "exercises": exercises,
    }


def generate_stage0_exam(seed: int | None = None) -> dict:
    rng = random.Random(seed if seed is not None else 2026)
    # 无放回分层抽样：高音白键 8 题 + 低音白键 7 题 + 升降号变化音 5 题，杜绝重复连抽同音
    treble_pool = [60, 62, 64, 65, 67, 69, 71, 72, 74, 76, 79]
    bass_pool = [48, 50, 52, 53, 55, 57, 59]
    acc_pool = [61, 63, 66, 68, 70]
    picked = (
        [(m, "treble") for m in rng.sample(treble_pool, 8)]
        + [(m, "bass") for m in rng.sample(bass_pool, 7)]
        + [(m, "treble") for m in rng.sample(acc_pool, 5)]
    )
    rng.shuffle(picked)
    theory_drills: list[dict] = [
        _make_staff_drill(i, m, clef=clef, is_core=True)
        for i, (m, clef) in enumerate(picked)
    ]
    for i, beats in enumerate(([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 1.5, 2.0, 3.0], [0.0, 0.5, 1.0, 2.0, 3.0], [0.0, 1.5, 2.0, 3.0])):
        theory_drills.append(_make_ear_rhythm(100 + i, beats, bpm=68))
    for i, mel in enumerate(([60, 62, 64], [67, 65, 64], [60, 64, 67, 64], [64, 62, 60, 67])):
        theory_drills.append(_make_ear_melody(100 + i, mel))

    p03 = generate_performance_session("0.3", seed=seed)["exercises"][0]
    p04 = generate_performance_session("0.4", seed=seed)["exercises"]
    return {
        "unit_id": "0.exam",
        "title": STAGE0_EXAM["title"],
        "theory_drills": theory_drills,
        "exercises": [p03, p04[1], p04[2]],
    }
