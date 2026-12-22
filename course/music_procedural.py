# -*- coding: utf-8 -*-
"""程序化无限生成引擎：Stage 0（0.1–0.10 + 0.exam）一对一规则 + Stage 1–4 无限生成与硬校验器。"""

from __future__ import annotations

import copy
import random
from typing import Any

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
    midi_to_name,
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

# 黑键音高集合（升降号校验用）
_BLACK_KEY_PCS = frozenset({1, 3, 6, 8, 10})

# 合法拍号到每小节拍数映射（均以四分音符为 1 拍）
_TIME_SIG_BEATS: dict[str, int] = {
    "2/4": 2,
    "3/4": 3,
    "4/4": 4,
}

# 合法力度记号集合
_VALID_DYNAMICS: tuple[str, ...] = ("p", "mp", "mf", "f", "cresc.", "dim.")

# Stage 0 全部 10 个单元 + 0.exam 一对一教学规则（rh_range/lh_range 与 practice_spec.py 严格对齐）
STAGE0_MUSIC_RULES: dict[str, dict[str, Any]] = {
    "0.1": {
        "title": "坐姿、手型、指法与黑键 2+3 坐标",
        "clef": "treble",
        "time_sigs": ["4/4"],
        "key": "C_maj",
        "rh_range": [60, 67],
        "lh_range": [],
        "rhythm": "basic",
        "bpm": [54, 66],
        "default_bpm": 60,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": False,
        "allow_eighth": False,
        "allow_dotted": False,
        "allow_rests": False,
        "allow_two_hands": False,
        "simultaneous_two_hands": False,
        "allow_dynamics": False,
        "textures": ["single_rh"],
        "tips": "右手五指位（C4–G4），指法 1–5 定位；用黑键 2+3 分组确认 C 与 F，稳拍落键。",
    },
    "0.2": {
        "title": "稳定拍、全/二/四分音符与休止符",
        "clef": "treble",
        "time_sigs": ["4/4"],
        "key": "C_maj",
        "rh_range": [60, 67],
        "lh_range": [],
        "rhythm": "basic",
        "bpm": [58, 72],
        "default_bpm": 64,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": False,
        "allow_eighth": False,
        "allow_dotted": False,
        "allow_rests": True,
        "allow_two_hands": False,
        "simultaneous_two_hands": False,
        "allow_dynamics": False,
        "textures": ["single_rh"],
        "tips": "右手五指位（C4–G4），分清全/二/四分音符与休止符时值，休止拍准时抬指留白。",
    },
    "0.3": {
        "title": "高音谱表识谱与级进/跳进听辨",
        "clef": "treble",
        "time_sigs": ["4/4"],
        "key": "C_maj",
        "rh_range": [60, 79],
        "lh_range": [],
        "rhythm": "basic",
        "bpm": [60, 72],
        "default_bpm": 66,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": False,
        "allow_eighth": False,
        "allow_dotted": False,
        "allow_rests": False,
        "allow_two_hands": False,
        "simultaneous_two_hands": False,
        "allow_dynamics": False,
        "textures": ["single_rh"],
        "tips": "高音谱表 C4–G5，锚点记忆 C4/G4/C5，留意旋律中的级进（相邻线间）与跳进（跨线/间）。",
    },
    "0.4": {
        "title": "拍号 2/4·3/4·4/4、八分音符与连断奏",
        "clef": "treble",
        "time_sigs": ["2/4", "3/4", "4/4"],
        "key": "C_maj",
        "rh_range": [60, 76],
        "lh_range": [],
        "rhythm": "eighth",
        "bpm": [60, 76],
        "default_bpm": 68,
        "num_bars": 4,
        "articulation": "legato_staccato",
        "allow_accidentals": False,
        "allow_eighth": True,
        "allow_dotted": False,
        "allow_rests": True,
        "allow_two_hands": False,
        "simultaneous_two_hands": False,
        "allow_dynamics": False,
        "textures": ["single_rh"],
        "tips": "看清拍号重音（2/4 强弱、3/4 强弱弱、4/4 强弱次强弱），八分音符均分半拍，区分连奏与断奏触键。",
    },
    "0.5": {
        "title": "低音谱表与大谱表单手交替",
        "clef": "grand",
        "time_sigs": ["4/4", "3/4"],
        "key": "C_maj",
        "rh_range": [60, 74],
        "lh_range": [48, 60],
        "rhythm": "basic",
        "bpm": [60, 74],
        "default_bpm": 66,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": False,
        "allow_eighth": False,
        "allow_dotted": False,
        "allow_rests": False,
        "allow_two_hands": True,
        "simultaneous_two_hands": False,
        "allow_dynamics": False,
        "textures": ["alternating_hands"],
        "tips": "低音谱表锚点 C3/F3/C4，左右手按小节交替接龙，禁止同时双手重叠落键。",
    },
    "0.6": {
        "title": "全半音、升降号、等音与 C 大调音阶",
        "clef": "grand",
        "time_sigs": ["4/4"],
        "key": "C_maj",
        "rh_range": [60, 74],
        "lh_range": [48, 60],
        "rhythm": "basic",
        "bpm": [58, 72],
        "default_bpm": 64,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": True,
        "allow_eighth": False,
        "allow_dotted": False,
        "allow_rests": False,
        "allow_two_hands": True,
        "simultaneous_two_hands": False,
        "allow_dynamics": False,
        "textures": ["alternating_hands", "scale_drill"],
        "tips": "区分半音（相邻键）与全音（隔一键），熟悉临时升降号与等音；C 大调音阶右手穿指严格走 1-2-3-1-2-3-4-5。",
    },
    "0.7": {
        "title": "附点节奏与力度表情记号",
        "clef": "grand",
        "time_sigs": ["3/4", "4/4"],
        "key": "C_maj",
        "rh_range": [60, 76],
        "lh_range": [48, 60],
        "rhythm": "dotted",
        "bpm": [60, 76],
        "default_bpm": 68,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": True,
        "allow_eighth": True,
        "allow_dotted": True,
        "allow_rests": False,
        "allow_two_hands": True,
        "simultaneous_two_hands": True,
        "allow_dynamics": True,
        "textures": ["pedal_bass_melody", "alternating_hands"],
        "tips": "附点音符延长自身时值的一半，稳住拍点别抢拍；按谱面力度（p / mp / mf / f / cresc. / dim.）做出清晰层次。",
    },
    "0.8": {
        "title": "二至五度音程与旋律回放",
        "clef": "grand",
        "time_sigs": ["4/4"],
        "key": "C_maj",
        "rh_range": [60, 76],
        "lh_range": [48, 60],
        "rhythm": "basic",
        "bpm": [60, 74],
        "default_bpm": 66,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": True,
        "allow_eighth": False,
        "allow_dotted": False,
        "allow_rests": False,
        "allow_two_hands": True,
        "simultaneous_two_hands": True,
        "allow_dynamics": False,
        "textures": ["interval_melody", "pedal_bass_melody"],
        "tips": "留意旋律与和声中的二至五度音程（m2/M2/m3/M3/P4/P5），边弹边辨识跨度与协和感。",
    },
    "0.9": {
        "title": "大小三和弦与 I–IV–V–I 低音骨架",
        "clef": "grand",
        "time_sigs": ["4/4", "3/4"],
        "key": "C_maj",
        "rh_range": [60, 76],
        "lh_range": [48, 60],
        "rhythm": "basic",
        "bpm": [60, 74],
        "default_bpm": 66,
        "num_bars": 4,
        "articulation": "normal",
        "allow_accidentals": True,
        "allow_eighth": False,
        "allow_dotted": False,
        "allow_rests": False,
        "allow_two_hands": True,
        "simultaneous_two_hands": True,
        "allow_dynamics": False,
        "textures": ["chord_bass_melody", "broken_triad", "block_triad"],
        "tips": "左手稳住 I–IV–V–I 低音骨架，右手围绕原位大小三和弦（C/F/G/Dm/Em/Am）和弦内音展开旋律。",
    },
    "0.10": {
        "title": "双手同步配合与声部力度平衡",
        "clef": "grand",
        "time_sigs": ["3/4", "4/4"],
        "key": "C_maj",
        "rh_range": [60, 76],
        "lh_range": [48, 60],
        "rhythm": "eighth",
        "bpm": [62, 78],
        "default_bpm": 70,
        "num_bars": 6,
        "articulation": "legato_staccato",
        "allow_accidentals": True,
        "allow_eighth": True,
        "allow_dotted": False,
        "allow_rests": False,
        "allow_two_hands": True,
        "simultaneous_two_hands": True,
        "allow_dynamics": True,
        "textures": ["chord_bass_melody", "pedal_bass_melody", "broken_triad"],
        "tips": "双手同步落拍：右手主旋律突出（mf–f），左手伴奏轻柔托底（p–mp），保持声部清晰与乐句呼吸。",
    },
    "0.exam": {
        "title": "Stage 0 综合考核",
        "clef": "grand",
        "time_sigs": ["3/4", "4/4"],
        "key": "C_maj",
        "rh_range": [60, 76],
        "lh_range": [48, 60],
        "rhythm": "dotted",
        "bpm": [62, 76],
        "default_bpm": 70,
        "num_bars": 6,
        "articulation": "legato_staccato",
        "allow_accidentals": True,
        "allow_eighth": True,
        "allow_dotted": True,
        "allow_rests": False,
        "allow_two_hands": True,
        "simultaneous_two_hands": True,
        "allow_dynamics": True,
        "textures": ["chord_bass_melody", "broken_triad", "pedal_bass_melody"],
        "tips": "Stage 0 综合视奏：包含附点节奏、双手同步配合、音程与三和弦色彩，先用 30 秒扫视调号拍号再稳拍完成。",
    },
}

# C 大调顺阶原位大小三和弦集合（供 0.9 / 0.10 / 0.exam 共用）
_STAGE0_TRIADS: list[tuple[str, str, list[int], int]] = [
    ("C 大三和弦 (C-E-G)", "C", [60, 64, 67], 48),
    ("F 大三和弦 (F-A-C)", "F", [65, 69, 72], 53),
    ("G 大三和弦 (G-B-D)", "G", [67, 71, 74], 55),
    ("D 小三和弦 (D-F-A)", "Dm", [62, 65, 69], 50),
    ("E 小三和弦 (E-G-B)", "Em", [64, 67, 71], 52),
    ("A 小三和弦 (A-C-E)", "Am", [69, 72, 76], 57),
]

# 二至五度常用音程（供 0.8 / 0.exam 使用）
_STAGE0_INTERVALS: tuple[int, ...] = (1, 2, 3, 4, 5, 7)

# 0.1 五指位标准指法映射
_C5_FINGER_MAP = {60: 1, 62: 2, 64: 3, 65: 4, 67: 5}


def _resolve_seed(seed: int | None) -> int:
    if seed is not None:
        return int(seed)
    return _SYS_RNG.randint(1, 2**31 - 1)


def _scale_pitches(key_name: str, low: int, high: int) -> list[int]:
    pcs = set(_SCALES.get(key_name, _SCALES["C_maj"]))
    return [m for m in range(low, high + 1) if (m % 12) in pcs]


def _nearest_in_scale(target: int, pool: list[int]) -> int:
    return min(pool, key=lambda x: abs(x - target))


def _melody_walk(
    rng: random.Random,
    pool: list[int],
    durs: list[float],
    end_tonic_pc: int,
    start_idx: int | None = None,
) -> list[tuple[int, float]]:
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
    patterns_3_basic = [[1.0, 1.0, 1.0], [2.0, 1.0], [1.0, 2.0]]
    patterns_3_eighth = [[1.0, 1.0, 1.0], [2.0, 1.0], [1.0, 0.5, 0.5, 1.0]]
    patterns_3_dotted = [[1.5, 0.5, 1.0], [1.0, 1.5, 0.5], [1.5, 0.5, 1.0], [2.0, 1.0]]
    patterns_2_basic = [[1.0, 1.0], [2.0]]
    patterns_2_eighth = [[1.0, 0.5, 0.5], [0.5, 0.5, 1.0], [1.0, 1.0]]
    patterns_2_dotted = [[1.5, 0.5], [1.0, 1.0]]

    bars: list[list[float]] = []
    for b in range(num_bars):
        if b == num_bars - 1:
            if beats_per_bar == 2:
                bars.append([2.0])
            elif beats_per_bar == 3:
                bars.append([3.0])
            else:
                bars.append([2.0, 2.0])
            continue
        if beats_per_bar == 2:
            pool = patterns_2_basic if mode == "basic" else (patterns_2_eighth if mode == "eighth" else patterns_2_dotted)
        elif beats_per_bar == 3:
            pool = patterns_3_basic if mode == "basic" else (patterns_3_eighth if mode == "eighth" else patterns_3_dotted)
        else:
            pool = patterns_4_basic if mode == "basic" else (patterns_4_eighth if mode == "eighth" else patterns_4_dotted)
        # 保证 dotted/eighth 模式下首小节必现目标节奏型
        if mode == "dotted" and b == 0:
            dotted_only = [p for p in pool if any(abs(x - 1.5) < 1e-6 for x in p)]
            bars.append(list(rng.choice(dotted_only or pool)))
        elif mode == "eighth" and b == 0:
            eighth_only = [p for p in pool if any(abs(x - 0.5) < 1e-6 for x in p)]
            bars.append(list(rng.choice(eighth_only or pool)))
        else:
            bars.append(list(rng.choice(pool)))
    return bars


def _parse_beats_per_bar(time_sig: str) -> int:
    ts = str(time_sig or "4/4").strip()
    if ts in _TIME_SIG_BEATS:
        return _TIME_SIG_BEATS[ts]
    if "/" in ts:
        num, den = ts.split("/", 1)
        if num.isdigit() and den.isdigit() and int(den) > 0:
            return max(1, int(round(int(num) * 4.0 / int(den))))
    return 4


def _clamp_bpm(raw_bpm: Any, low: int, high: int, default: int) -> int:
    try:
        val = int(round(float(raw_bpm)))
    except Exception:
        return default
    return max(low, min(high, val))


def _extract_design_hints(rule: dict[str, Any], design_brief: dict[str, Any] | None, rng: random.Random) -> dict[str, Any]:
    """把可选 AI 设计单钳制到当前 Stage 0 单元白名单内，杜绝越级参数。"""
    brief = design_brief if isinstance(design_brief, dict) else {}
    allowed_ts = list(rule.get("time_sigs") or ["4/4"])
    req_ts = str(brief.get("time_sig") or "").strip()
    time_sig = req_ts if req_ts in allowed_ts else rng.choice(allowed_ts)

    bpm_lo, bpm_hi = rule.get("bpm") or [60, 72]
    bpm = _clamp_bpm(brief.get("bpm"), int(bpm_lo), int(bpm_hi), int(rule.get("default_bpm") or bpm_lo))

    allowed_tex = list(rule.get("textures") or ["single_rh"])
    req_tex = str(brief.get("texture") or "").strip()
    texture = req_tex if req_tex in allowed_tex else rng.choice(allowed_tex)

    mood = str(brief.get("mood") or "").strip()[:40]
    title = str(brief.get("title") or "").strip()[:60]
    rhythm_focus = str(brief.get("rhythm_focus") or "").strip()[:60]
    raw_dyn = brief.get("dynamics_plan")
    dyn_plan: list[str] = []
    if isinstance(raw_dyn, list):
        for d in raw_dyn:
            ds = str(d or "").strip()
            if ds in _VALID_DYNAMICS and ds not in dyn_plan:
                dyn_plan.append(ds)
    elif isinstance(raw_dyn, str):
        for tok in raw_dyn.replace("→", ",").replace("->", ",").replace(" ", ",").split(","):
            ds = tok.strip()
            if ds in _VALID_DYNAMICS and ds not in dyn_plan:
                dyn_plan.append(ds)

    return {
        "time_sig": time_sig,
        "bpm": bpm,
        "texture": texture,
        "mood": mood,
        "title": title,
        "rhythm_focus": rhythm_focus,
        "dynamics_plan": dyn_plan,
    }


def _pick_dynamic_for_bar(bar_idx: int, num_bars: int, dyn_plan: list[str], rng: random.Random) -> str:
    if dyn_plan:
        return dyn_plan[min(bar_idx, len(dyn_plan) - 1)]
    arcs = [
        ["p", "cresc.", "f", "dim.", "mp", "p"],
        ["mp", "mf", "f", "dim.", "p", "mp"],
        ["p", "mp", "mf", "cresc.", "f", "dim."],
    ]
    arc = rng.choice(arcs) if num_bars <= 4 else arcs[0]
    return arc[bar_idx % len(arc)]


def _make_bar_notes_from_walk(
    walk: list[tuple[int, float]],
    start_beat: float,
    hand: str,
    *,
    finger_map: dict[int, int] | None = None,
    rest_bar_idx: int | None = None,
    bar_idx: int = 0,
    staccato_mode: bool = False,
    dyn: str = "",
    rng: random.Random | None = None,
) -> list[dict]:
    """把单小节音高+时值序列转成乐谱音符 dict 列表。"""
    out: list[dict] = []
    cur = start_beat
    for k, (m, d) in enumerate(walk):
        item: dict[str, Any] = {
            "midi": int(m),
            "beat": round(float(cur), 6),
            "dur": float(d),
            "hand": hand,
        }
        if finger_map and m in finger_map:
            item["finger"] = int(finger_map[m])
        # 仅在允许休止符的单元、且非最后一小节时插入休止拍
        if rest_bar_idx is not None and bar_idx == rest_bar_idx and k == len(walk) - 1 and d >= 1.0 and len(walk) >= 2:
            item["rest"] = True
        if staccato_mode and d <= 1.0 and (rng is None or rng.random() < 0.65):
            item["staccato"] = True
        if dyn and k == 0:
            item["dyn"] = dyn
        out.append(item)
        cur += float(d)
    return out


def _build_stage0_score(
    uid: str,
    rng: random.Random,
    used_seed: int,
    design_brief: dict[str, Any] | None = None,
) -> dict:
    """按 STAGE0_MUSIC_RULES 为 0.1..0.10 及 0.exam 精准生成合规乐谱。"""
    rule = STAGE0_MUSIC_RULES.get(uid, STAGE0_MUSIC_RULES["0.1"])
    hints = _extract_design_hints(rule, design_brief, rng)
    key_name = str(rule.get("key") or "C_maj")
    clef = str(rule.get("clef") or "treble")
    time_sig = hints["time_sig"]
    beats_per_bar = _parse_beats_per_bar(time_sig)
    bpm = hints["bpm"]
    num_bars = int(rule.get("num_bars") or 4)
    articulation = str(rule.get("articulation") or "normal")
    tips = str(rule.get("tips") or "")
    rh_lo, rh_hi = rule.get("rh_range") or [60, 67]
    lh_range = rule.get("lh_range") or []
    rh_pool = _scale_pitches(key_name, int(rh_lo), int(rh_hi))
    lh_pool = _scale_pitches(key_name, int(lh_range[0]), int(lh_range[1])) if len(lh_range) == 2 else []
    notes: list[dict] = []

    if uid == "0.1":
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "basic")
        durs = [d for bar in bars for d in bar]
        walk = _melody_walk(rng, rh_pool, durs, 0, start_idx=0)
        beat = 0.0
        for m, d in walk:
            notes.append({
                "midi": int(m),
                "beat": round(beat, 6),
                "dur": float(d),
                "hand": "R",
                "finger": _C5_FINGER_MAP.get(m, 1),
            })
            beat += float(d)

    elif uid == "0.2":
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "basic")
        rest_bar = rng.randrange(0, max(1, num_bars - 1))
        beat = 0.0
        for bi, bar in enumerate(bars):
            walk = _melody_walk(rng, rh_pool, bar, 0, start_idx=0 if bi == 0 else None)
            notes.extend(_make_bar_notes_from_walk(
                walk, beat, "R", finger_map=_C5_FINGER_MAP, rest_bar_idx=rest_bar, bar_idx=bi, rng=rng
            ))
            beat += float(beats_per_bar)

    elif uid == "0.3":
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "basic")
        durs = [d for bar in bars for d in bar]
        # 混合级进与跳进（三度~五度）以锻炼高音谱表识谱
        idx = rng.randrange(0, min(5, len(rh_pool)))
        walk_s03: list[tuple[int, float]] = []
        for k, d in enumerate(durs):
            if k == len(durs) - 1:
                tonics = [m for m in rh_pool if m % 12 == 0]
                m = min(tonics, key=lambda x: abs(x - rh_pool[idx])) if tonics else rh_pool[idx]
            else:
                step = rng.choice([-3, -2, -1, 1, 1, 2, 3, 4])
                idx = max(0, min(len(rh_pool) - 1, idx + step))
                m = rh_pool[idx]
            walk_s03.append((m, float(d)))
        beat = 0.0
        for m, d in walk_s03:
            notes.append({"midi": int(m), "beat": round(beat, 6), "dur": float(d), "hand": "R"})
            beat += float(d)

    elif uid == "0.4":
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "eighth")
        staccato_bar = rng.choice([0, 1, 2]) if num_bars >= 3 else 1
        beat = 0.0
        for bi, bar in enumerate(bars):
            walk = _melody_walk(rng, rh_pool, bar, 0 if bi == num_bars - 1 else rng.choice([0, 4, 7]))
            notes.extend(_make_bar_notes_from_walk(
                walk,
                beat,
                "R",
                staccato_mode=(bi == staccato_bar),
                rng=rng,
            ))
            beat += float(beats_per_bar)

    elif uid == "0.5":
        # 大谱表单手交替：奇偶小节严格切换左右手，绝不重叠
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "basic")
        start_hand = rng.choice(["R", "L"])
        beat = 0.0
        for bi, bar in enumerate(bars):
            hand = start_hand if bi % 2 == 0 else ("L" if start_hand == "R" else "R")
            pool = rh_pool if hand == "R" else lh_pool
            end_pc = 0 if bi == num_bars - 1 else rng.choice([0, 4, 7])
            walk = _melody_walk(rng, pool, bar, end_pc)
            notes.extend(_make_bar_notes_from_walk(walk, beat, hand, rng=rng))
            beat += float(beats_per_bar)

    elif uid == "0.6":
        # C 大调音阶标准穿指指法（1-2-3-1-2-3-4-5）+ 临时升降号半音/等音认知（单手交替，不重叠）
        if hints["texture"] == "scale_drill":
            asc = [
                (60, 1), (62, 2), (64, 3), (65, 1),
                (67, 2), (69, 3), (71, 4), (72, 5),
            ]
            desc = [
                (72, 5), (71, 4), (69, 3), (67, 2),
                (65, 1), (64, 3), (62, 2), (60, 1),
            ]
            for k, (m, f) in enumerate(asc):
                notes.append({"midi": m, "beat": float(k), "dur": 1.0, "hand": "R", "finger": f})
            for k, (m, f) in enumerate(desc):
                notes.append({"midi": m, "beat": float(8 + k), "dur": 1.0, "hand": "R", "finger": f})
            tips = "C 大调音阶一八度：上行 1-2-3-1-2-3-4-5（拇指从 3 指下穿过），下行 5-4-3-2-1-3-2-1（3 指从 1 指上跨过）。"
        else:
            bars = _rhythm_bars(rng, num_bars, beats_per_bar, "basic")
            beat = 0.0
            scale_up = [(60, 1), (62, 2), (64, 3), (65, 1)]
            scale_dn = [(67, 2), (69, 3), (71, 4), (72, 5)]
            for k, (m, f) in enumerate(scale_up):
                notes.append({"midi": m, "beat": beat + k, "dur": 1.0, "hand": "R", "finger": f})
            beat += 4.0
            for k, (m, f) in enumerate(scale_dn):
                notes.append({"midi": m, "beat": beat + k, "dur": 1.0, "hand": "R", "finger": f})
            beat += 4.0
            acc_pair = rng.choice([(54, "F#3"), (58, "Bb3"), (51, "Eb3")])
            lh_bar = [(48, 1.0, ""), (53, 1.0, ""), (acc_pair[0], 1.0, acc_pair[1]), (55, 1.0, "")]
            for k, (m, d, sp) in enumerate(lh_bar):
                item: dict[str, Any] = {"midi": m, "beat": beat + k, "dur": d, "hand": "L"}
                if sp:
                    item["spelling"] = sp
                notes.append(item)
            beat += 4.0
            walk = _melody_walk(rng, rh_pool, bars[-1], 0)
            notes.extend(_make_bar_notes_from_walk(walk, beat, "R", rng=rng))

    elif uid == "0.7":
        # 附点节奏 + 力度表情记号（p/mp/mf/f/cresc./dim.）
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "dotted")
        prog = rng.choice([[48, 53, 55, 48], [48, 57, 53, 48]])
        beat = 0.0
        for bi, bar in enumerate(bars):
            dyn = _pick_dynamic_for_bar(bi, num_bars, hints["dynamics_plan"], rng)
            if hints["texture"] == "pedal_bass_melody":
                lh_m = prog[bi % len(prog)]
                lh_row: dict[str, Any] = {"midi": lh_m, "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "L"}
                if bi == 0:
                    lh_row["dyn"] = "mp"
                notes.append(lh_row)
                walk = _melody_walk(rng, rh_pool, bar, 0 if bi == num_bars - 1 else (lh_m % 12))
                notes.extend(_make_bar_notes_from_walk(walk, beat, "R", dyn=dyn, rng=rng))
            else:
                hand = "R" if bi % 2 == 0 else "L"
                pool = rh_pool if hand == "R" else lh_pool
                walk = _melody_walk(rng, pool, bar, 0 if bi == num_bars - 1 else rng.choice([0, 4, 7]))
                notes.extend(_make_bar_notes_from_walk(walk, beat, hand, dyn=dyn, rng=rng))
            beat += float(beats_per_bar)

    elif uid == "0.8":
        # 强调二至五度音程（m2/M2/m3/M3/P4/P5）
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "basic")
        prog = [48, 53, 55, 48]
        beat = 0.0
        cur_m = rng.choice([60, 62, 64, 65, 67])
        for bi, bar in enumerate(bars):
            notes.append({"midi": prog[bi % len(prog)], "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "L"})
            rb = beat
            for ki, d in enumerate(bar):
                if bi == num_bars - 1 and ki == len(bar) - 1:
                    cur_m = 60 if cur_m < 66 else 72
                elif ki > 0:
                    iv = rng.choice(_STAGE0_INTERVALS)
                    sign = rng.choice([1, -1])
                    cand = cur_m + sign * iv
                    if cand < int(rh_lo) or cand > int(rh_hi):
                        cand = cur_m - sign * iv
                    cand = max(int(rh_lo), min(int(rh_hi), cand))
                    if cand % 12 in _BLACK_KEY_PCS and rng.random() < 0.55:
                        cand = _nearest_in_scale(cand, rh_pool)
                    cur_m = cand
                notes.append({"midi": int(cur_m), "beat": round(rb, 6), "dur": float(d), "hand": "R"})
                rb += float(d)
            beat += float(beats_per_bar)

    elif uid == "0.9":
        # 大小三和弦原位（C/F/G/Dm/Em/Am）与 I–IV–V–I 低音骨架
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "basic")
        prog_names = rng.choice([["C", "F", "G", "C"], ["C", "Dm", "G", "C"], ["C", "Am", "F", "C"], ["C", "Em", "F", "C"]])
        triad_by_sym = {sym: (ms, lh_root) for _, sym, ms, lh_root in _STAGE0_TRIADS}
        beat = 0.0
        for bi, bar in enumerate(bars):
            sym = prog_names[bi % len(prog_names)]
            triad_ms, lh_root = triad_by_sym[sym]
            notes.append({"midi": int(lh_root), "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "L"})
            if hints["texture"] == "block_triad" and bi < num_bars - 1:
                for m in triad_ms:
                    notes.append({"midi": int(m), "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "R"})
            elif hints["texture"] == "broken_triad":
                rb = beat
                for ki, d in enumerate(bar):
                    m = triad_ms[ki % len(triad_ms)]
                    notes.append({"midi": int(m), "beat": round(rb, 6), "dur": float(d), "hand": "R"})
                    rb += float(d)
            else:
                chord_tones = [m for m in rh_pool if m % 12 in {x % 12 for x in triad_ms}]
                pool = chord_tones if len(chord_tones) >= 2 else rh_pool
                walk = _melody_walk(rng, pool, bar, triad_ms[0] % 12)
                notes.extend(_make_bar_notes_from_walk(walk, beat, "R", rng=rng))
            beat += float(beats_per_bar)

    elif uid == "0.10":
        # 双手同步配合 + 主旋律/伴奏声部力度平衡 + 综合小品视奏
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "eighth")
        prog = rng.choice([[48, 57, 53, 55, 53, 48], [48, 53, 55, 57, 53, 48]])
        beat = 0.0
        for bi, bar in enumerate(bars):
            root = prog[bi % len(prog)]
            fifth = root + 7 if root + 7 <= 60 else root + 4
            lh_dyn = "p" if bi == 0 else ("mp" if bi == 3 else "")
            rh_dyn = _pick_dynamic_for_bar(bi, num_bars, hints["dynamics_plan"] or ["mf", "mf", "f", "mp", "cresc.", "mf"], rng)
            if hints["texture"] == "broken_triad" and beats_per_bar == 4 and bi < num_bars - 1:
                for k, m in enumerate((root, fifth, root + 4, fifth)):
                    lh_m = min(60, m)
                    row: dict[str, Any] = {"midi": int(lh_m), "beat": round(beat + k, 6), "dur": 1.0, "hand": "L"}
                    if lh_dyn and k == 0:
                        row["dyn"] = lh_dyn
                    notes.append(row)
            else:
                row = {"midi": int(root), "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "L"}
                if lh_dyn:
                    row["dyn"] = lh_dyn
                notes.append(row)
            walk = _melody_walk(rng, rh_pool, bar, 0 if bi == num_bars - 1 else (root % 12))
            notes.extend(_make_bar_notes_from_walk(walk, beat, "R", staccato_mode=(bi % 3 == 1), dyn=rh_dyn, rng=rng))
            beat += float(beats_per_bar)

    else:  # 0.exam
        # Stage 0 综合考核：3/4 或 4/4、含附点、双手配合、音程与三和弦
        bars = _rhythm_bars(rng, num_bars, beats_per_bar, "dotted")
        prog_syms = ["C", "F", "Dm", "G", "F", "C"][:num_bars]
        triad_by_sym = {sym: (ms, lh_root) for _, sym, ms, lh_root in _STAGE0_TRIADS}
        beat = 0.0
        for bi, bar in enumerate(bars):
            sym = prog_syms[bi % len(prog_syms)]
            triad_ms, lh_root = triad_by_sym[sym]
            rh_dyn = _pick_dynamic_for_bar(bi, num_bars, hints["dynamics_plan"] or ["mp", "mf", "cresc.", "f", "dim.", "mf"], rng)
            if bi == 0:
                notes.append({"midi": int(lh_root), "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "L", "dyn": "p"})
            elif bi % 2 == 1 and beats_per_bar == 4:
                notes.append({"midi": int(lh_root), "beat": round(beat, 6), "dur": 2.0, "hand": "L"})
                fifth = min(60, lh_root + 7)
                notes.append({"midi": int(fifth), "beat": round(beat + 2.0, 6), "dur": 2.0, "hand": "L"})
            else:
                notes.append({"midi": int(lh_root), "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "L"})
            chord_pcs = {x % 12 for x in triad_ms}
            pool = [m for m in rh_pool if m % 12 in chord_pcs or m % 12 in (0, 2, 4, 5, 7, 9, 11)]
            walk = _melody_walk(rng, pool, bar, 0 if bi == num_bars - 1 else (triad_ms[0] % 12))
            notes.extend(_make_bar_notes_from_walk(walk, beat, "R", staccato_mode=(bi == 2), dyn=rh_dyn, rng=rng))
            beat += float(beats_per_bar)

    label_title = hints["title"] or f"视奏 · {rule['title']}"
    mood_suffix = f" · {hints['mood']}" if hints["mood"] else ""
    return {
        "id": f"sr_{uid.replace('.', '_')}_{used_seed % 100000}",
        "title": f"{label_title}{mood_suffix}",
        "kind": "sight_reading",
        "unit_id": uid,
        "clef": clef,
        "time_sig": time_sig,
        "key": key_name,
        "target_bpm": bpm,
        "prep_sec": 30,
        "articulation": articulation,
        "texture": hints["texture"],
        "tips": tips,
        "notes": notes,
        "seed": used_seed,
        "auto_generated": True,
    }


def validate_generated_score(exercise: dict, unit_id: str | None = None) -> list[str]:
    """硬校验生成乐谱的拍数、音域、手别、黑键/双手越级及重复音符，返回错误列表（空列表表示通过）。"""
    errors: list[str] = []
    if not isinstance(exercise, dict):
        return ["exercise 不是字典对象"]

    notes = exercise.get("notes")
    if not isinstance(notes, list) or not notes:
        return ["notes 列表为空或格式非法"]

    time_sig = str(exercise.get("time_sig") or "4/4").strip()
    beats_per_bar = float(_parse_beats_per_bar(time_sig))
    uid = str(unit_id or exercise.get("unit_id") or "").strip() or None
    rule = STAGE0_MUSIC_RULES.get(uid) if uid else None

    seen_keys: set[tuple[str, int, float]] = set()
    hand_intervals: list[tuple[str, float, float]] = []
    by_hand_bar: dict[tuple[str, int], dict[float, float]] = {}
    eps = 1e-4

    for idx, n in enumerate(notes):
        if not isinstance(n, dict):
            errors.append(f"notes[{idx}] 不是字典")
            continue
        midi = n.get("midi")
        beat = n.get("beat")
        dur = n.get("dur")
        hand = n.get("hand")
        is_rest = bool(n.get("rest"))

        if not isinstance(midi, int) or isinstance(midi, bool):
            errors.append(f"notes[{idx}] midi 非整数: {midi!r}")
            continue
        if not (21 <= midi <= 108):
            errors.append(f"notes[{idx}] midi 超出钢琴范围 [21,108]: {midi}")

        if not isinstance(beat, (int, float)) or isinstance(beat, bool) or float(beat) < -eps:
            errors.append(f"notes[{idx}] beat 非法: {beat!r}")
            continue
        beat_f = float(beat)

        if not isinstance(dur, (int, float)) or isinstance(dur, bool) or float(dur) <= eps:
            errors.append(f"notes[{idx}] dur 非正数: {dur!r}")
            continue
        dur_f = float(dur)

        if hand not in ("R", "L"):
            errors.append(f"notes[{idx}] hand 非法: {hand!r}")
            continue

        # 重复音符检查（相同 hand, midi, beat）
        dup_key = (hand, midi, round(beat_f, 4))
        if dup_key in seen_keys:
            errors.append(f"notes[{idx}] 存在重复音符 (hand={hand}, midi={midi}, beat={beat_f})")
        else:
            seen_keys.add(dup_key)

        # 单元级硬约束
        if rule is not None and not is_rest:
            if uid in ("0.1", "0.2", "0.3", "0.4") and hand != "R":
                errors.append(f"notes[{idx}] 单元 {uid} 禁止左手音符 (hand={hand})")
            if uid in ("0.1", "0.2", "0.3", "0.4", "0.5") and (midi % 12) in _BLACK_KEY_PCS:
                errors.append(f"notes[{idx}] 单元 {uid} 禁止黑键升降号 (midi={midi}, {midi_to_name(midi)})")
            rh_rng = rule.get("rh_range") or []
            lh_rng = rule.get("lh_range") or []
            if hand == "R" and len(rh_rng) == 2:
                if not (int(rh_rng[0]) - 2 <= midi <= int(rh_rng[1]) + 2):
                    errors.append(f"notes[{idx}] 单元 {uid} 右手 midi={midi} 超出范围 {rh_rng}")
            if hand == "L" and len(lh_rng) == 2:
                if not (int(lh_rng[0]) - 2 <= midi <= int(lh_rng[1]) + 2):
                    errors.append(f"notes[{idx}] 单元 {uid} 左手 midi={midi} 超出范围 {lh_rng}")

        if not is_rest:
            hand_intervals.append((hand, beat_f, beat_f + dur_f))

        bar_idx = int((beat_f + eps) // beats_per_bar)
        bar_end = (bar_idx + 1) * beats_per_bar
        if beat_f + dur_f > bar_end + eps:
            errors.append(f"notes[{idx}] 跨小节越界 (beat={beat_f}, dur={dur_f}, bar={bar_idx}, time_sig={time_sig})")
        onset_map = by_hand_bar.setdefault((hand, bar_idx), {})
        rk = round(beat_f, 4)
        onset_map[rk] = max(onset_map.get(rk, 0.0), dur_f)

    for (hand, bar_idx), onset_map in sorted(by_hand_bar.items()):
        total = sum(onset_map.values())
        if abs(total - beats_per_bar) > eps:
            errors.append(f"第 {bar_idx + 1} 小节 ({hand} 手) 总拍数 {total:.4f} 与拍号 {time_sig} ({beats_per_bar:.0f} 拍) 不符")

    # 0.1–0.5 严禁双手同时同拍重叠
    if uid in ("0.1", "0.2", "0.3", "0.4", "0.5"):
        r_iv = [(s, e) for h, s, e in hand_intervals if h == "R"]
        l_iv = [(s, e) for h, s, e in hand_intervals if h == "L"]
        for rs, re_ in r_iv:
            for ls, le in l_iv:
                if rs < le - eps and ls < re_ - eps:
                    errors.append(f"单元 {uid} 存在双手同时重叠 (R:[{rs},{re_}] 与 L:[{ls},{le}])")
                    break
            else:
                continue
            break

    return errors


def generate_sight_reading(
    unit_id: str,
    seed: int | None = None,
    *,
    design_brief: dict[str, Any] | None = None,
) -> dict:
    """按单元规则程序化生成不重样的合法视奏乐谱（支持 Stage 0 全 11 单元与可选 AI 设计单）。"""
    uid = str(unit_id or "0.1")
    used_seed = _resolve_seed(seed)
    rng = random.Random(used_seed)

    stage = int(uid.split(".")[0]) if "." in uid and uid.split(".")[0].isdigit() else 0
    if stage == 0:
        return _build_stage0_score(uid, rng, used_seed, design_brief=design_brief)

    # Stage 1–4 调性与织体视奏
    notes: list[dict] = []
    key_choices = {
        1: ["C_maj", "G_maj", "F_maj", "D_maj", "A_min"],
        2: ["G_maj", "F_maj", "D_maj", "A_maj", "Bb_maj", "Eb_maj"],
        3: ["C_maj", "G_maj", "F_maj", "D_maj", "A_min", "Bb_maj"],
        4: ["D_maj", "A_maj", "Bb_maj", "Eb_maj", "A_min", "G_maj"],
    }.get(stage, ["C_maj"])
    key_name = rng.choice(key_choices)
    clef, time_sig = "grand", "4/4"
    base_bpm = {1: 72, 2: 78, 3: 84, 4: 90}.get(stage, 76)
    bpm = _clamp_bpm(design_brief.get("bpm") if isinstance(design_brief, dict) else None, base_bpm - 10, base_bpm + 12, base_bpm)
    num_bars = 8 if stage <= 2 else rng.choice([8, 10])
    rhythm_mode = "eighth" if stage == 1 else "dotted"
    bars = _rhythm_bars(rng, num_bars, 4, rhythm_mode)

    scale_lh = _scale_pitches(key_name, 43, 59)
    scale_lh_roots = _scale_pitches(key_name, 43, 52) or scale_lh
    scale_rh = _scale_pitches(key_name, 60, 79)
    tonic_pc = _SCALES[key_name][0]
    # 构造和声根音进行（I, IV, V, vi, ii）
    deg_offsets = [0, 3, 4, 0] if num_bars == 4 else [0, 5, 3, 4, 0, 1, 4, 0, 3, 0][:num_bars]
    allowed_tex = ["alberti", "broken", "block", "counterpoint"] if stage >= 2 else ["alberti", "block"]
    req_tex = str(design_brief.get("texture") or "").strip() if isinstance(design_brief, dict) else ""
    texture = req_tex if req_tex in allowed_tex else rng.choice(allowed_tex)
    beat = 0.0
    for bi, bar in enumerate(bars):
        deg = deg_offsets[bi % len(deg_offsets)]
        root_pc = _SCALES[key_name][deg % 7]
        third_pc = _SCALES[key_name][(deg + 2) % 7]
        fifth_pc = _SCALES[key_name][(deg + 4) % 7]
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
        "unit_id": uid,
        "clef": clef,
        "time_sig": time_sig,
        "key": key_name,
        "target_bpm": bpm,
        "prep_sec": 30,
        "articulation": "normal",
        "texture": texture,
        "tips": tips,
        "notes": notes,
        "seed": used_seed,
        "auto_generated": True,
    }


def _make_dynamics_choice(idx: int, prompt: str, answer: str) -> dict:
    """构造力度表情记号辨识选择题。"""
    options = [
        {"value": "p", "label": "p（弱）"},
        {"value": "mp", "label": "mp（中弱）"},
        {"value": "mf", "label": "mf（中强）"},
        {"value": "f", "label": "f（强）"},
        {"value": "cresc.", "label": "cresc.（渐强）"},
        {"value": "dim.", "label": "dim.（渐弱）"},
    ]
    return {
        "id": f"d_dyn_{idx}_{answer}",
        "kind": "choice",
        "prompt": prompt,
        "hint": "结合常见音乐力度记号含义判断",
        "target": {"answer": answer, "choices": options},
        "is_core_staff": False,
    }


def _build_stage0_theory(uid: str, rng: random.Random, bpm: int) -> tuple[list[dict], list[dict]]:
    """按 Stage 0 全部 10 个单元 + 0.exam 精准生成乐理与练耳题库。"""
    from .music_stages import _make_ear_choice

    drills: list[dict] = []
    quiz: list[dict] = []

    if uid == "0.1":
        pool = [60, 62, 64, 65, 67]
        for i in range(5):
            drills.append(_make_note_drill(i, pool[i], is_core=True))
        drills.append(_make_note_drill(5, rng.choice([60, 65]), is_core=True))
        for i in range(2):
            a, b = rng.sample(pool, 2)
            drills.append(_make_ear_direction(i, a, b))
        quiz = [
            _make_note_drill(10 + i, m, is_core=True) for i, m in enumerate(rng.sample(pool, 3))
        ] + [_make_ear_direction(10, *rng.sample(pool, 2))]

    elif uid == "0.2":
        pool = [60, 62, 64, 65, 67]
        for i, m in enumerate(rng.sample(pool, 3)):
            drills.append(_make_note_drill(i, m, is_core=True))
        rhythm_patterns = [
            [0.0, 1.0, 2.0, 3.0],
            [0.0, 2.0],
            [0.0, 1.0, 2.0],
            [0.0, 2.0, 3.0],
            [0.0, 1.0, 3.0],
        ]
        for i, beats in enumerate(rng.sample(rhythm_patterns, 4)):
            drills.append(_make_ear_rhythm(i, beats, bpm=bpm))
        quiz = [
            _make_ear_rhythm(10, rng.choice(rhythm_patterns), bpm=bpm),
            _make_ear_rhythm(11, rng.choice(rhythm_patterns), bpm=bpm),
            _make_note_drill(10, rng.choice(pool), is_core=True),
        ]

    elif uid == "0.3":
        pool = [60, 62, 64, 65, 67, 69, 71, 72, 74, 76, 79]
        for i, m in enumerate(rng.sample(pool, 6)):
            drills.append(_make_staff_drill(i, m, clef="treble"))
        for i in range(4):
            a = rng.choice(pool[:-3])
            b = a + rng.choice([1, 2, 4, 5, 7])
            drills.append(_make_ear_step_skip(i, a, b, mode="step_skip"))
        quiz = [
            _make_staff_drill(10 + i, m, clef="treble") for i, m in enumerate(rng.sample(pool, 4))
        ] + [_make_ear_step_skip(10, 62, rng.choice([64, 67]), mode="step_skip")]

    elif uid == "0.4":
        pool = [60, 62, 64, 65, 67, 69, 71, 72, 74, 76]
        for i, m in enumerate(rng.sample(pool, 4)):
            drills.append(_make_staff_drill(i, m, clef="treble"))
        eighth_pats = [
            [0.0, 1.0, 1.5, 2.0, 3.0],
            [0.0, 0.5, 1.0, 2.0, 3.0],
            [0.0, 1.0, 2.0, 2.5],
            [0.0, 0.5, 1.0, 1.5],
        ]
        for i, beats in enumerate(rng.sample(eighth_pats, 4)):
            drills.append(_make_ear_rhythm(i, beats, bpm=bpm))
        quiz = [
            _make_staff_drill(10, rng.choice(pool), "treble"),
            _make_staff_drill(11, rng.choice(pool), "treble"),
            _make_ear_rhythm(10, rng.choice(eighth_pats), bpm=bpm),
            _make_ear_rhythm(11, rng.choice(eighth_pats), bpm=bpm),
        ]

    elif uid == "0.5":
        bass_pool = [48, 50, 52, 53, 55, 57, 59, 60]
        treble_pool = [60, 62, 64, 65, 67, 69, 72, 74]
        for i, m in enumerate(rng.sample(bass_pool, 5)):
            drills.append(_make_staff_drill(i, m, clef="bass"))
        for i, m in enumerate(rng.sample(treble_pool, 3)):
            drills.append(_make_staff_drill(20 + i, m, clef="treble"))
        for i in range(2):
            drills.append(_make_ear_direction(i, *rng.sample(bass_pool, 2)))
        quiz = [
            _make_staff_drill(10, rng.choice(bass_pool), "bass"),
            _make_staff_drill(11, rng.choice(bass_pool), "bass"),
            _make_staff_drill(12, rng.choice(treble_pool), "treble"),
            _make_ear_direction(10, *rng.sample(bass_pool, 2)),
        ]

    elif uid == "0.6":
        acc_pool = [61, 63, 66, 68, 70]
        white_pool = [60, 62, 64, 65, 67, 69, 71, 72]
        for i, m in enumerate(rng.sample(acc_pool, 4)):
            drills.append(_make_note_drill(i, m, is_core=True))
        for i in range(4):
            a = rng.choice([60, 62, 64, 65, 67])
            b = a + rng.choice([1, 2])
            drills.append(_make_ear_step_skip(i, a, b, mode="half_whole"))
        for i in range(2):
            drills.append(_make_staff_drill(30 + i, rng.choice(white_pool), clef="treble"))
        quiz = [
            _make_note_drill(10, rng.choice(acc_pool), is_core=True),
            _make_note_drill(11, rng.choice(acc_pool), is_core=True),
            _make_ear_step_skip(10, 60, rng.choice([61, 62]), mode="half_whole"),
            _make_ear_step_skip(11, 64, rng.choice([65, 66]), mode="half_whole"),
        ]

    elif uid == "0.7":
        dotted_pats = [
            [0.0, 1.5, 2.0, 3.0],
            [0.0, 0.5, 2.0, 3.0],
            [0.0, 1.0, 2.5, 3.0],
            [0.0, 1.5, 2.0],
        ]
        for i, beats in enumerate(rng.sample(dotted_pats, 4)):
            drills.append(_make_ear_rhythm(i, beats, bpm=bpm))
        dyn_prompts = [
            ("乐谱标注「逐渐增强音量」应使用哪一个记号？", "cresc."),
            ("乐谱标注「逐渐减弱音量」应使用哪一个记号？", "dim."),
            ("乐谱标注「中强」应使用哪一个力度记号？", "mf"),
            ("乐谱标注「弱」应使用哪一个力度记号？", "p"),
            ("乐谱标注「中弱」应使用哪一个力度记号？", "mp"),
            ("乐谱标注「强」应使用哪一个力度记号？", "f"),
        ]
        for i, (pr, ans) in enumerate(rng.sample(dyn_prompts, 4)):
            drills.append(_make_dynamics_choice(i, pr, ans))
        quiz = [
            _make_ear_rhythm(10, rng.choice(dotted_pats), bpm=bpm),
            _make_dynamics_choice(10, *rng.choice(dyn_prompts)),
            _make_dynamics_choice(11, *rng.choice(dyn_prompts)),
        ]

    elif uid == "0.8":
        for i in range(6):
            a = rng.choice([60, 62, 64, 65, 67])
            iv = rng.choice(_STAGE0_INTERVALS)
            drills.append(_make_ear_interval(i, a, a + iv))
        for i in range(3):
            mel = [rng.choice([60, 62, 64, 65, 67, 69]) for _ in range(rng.choice([3, 4]))]
            drills.append(_make_ear_melody(i, mel))
        quiz = [
            _make_ear_interval(10, 60, 60 + rng.choice(_STAGE0_INTERVALS)),
            _make_ear_interval(11, 62, 62 + rng.choice(_STAGE0_INTERVALS)),
            _make_ear_interval(12, 64, 64 + rng.choice(_STAGE0_INTERVALS)),
            _make_ear_melody(10, rng.sample([60, 62, 64, 65, 67], 4)),
        ]

    elif uid == "0.9":
        for i, (lbl, _sym, ms, _lh) in enumerate(rng.sample(_STAGE0_TRIADS, 4)):
            drills.append(_make_chord_drill(i, lbl, ms))
        for i in range(3):
            _lbl, sym, ms, _lh = rng.choice(_STAGE0_TRIADS)
            ans = "min" if sym.endswith("m") else "maj"
            drills.append(_make_ear_choice(
                i,
                "听辨三和弦色彩：大三明朗还是小三柔和？",
                "留意根音到三音的距离：大三度=大三和弦，小三度=小三和弦",
                [ms],
                ans,
                [{"value": "maj", "label": "大三和弦"}, {"value": "min", "label": "小三和弦"}],
            ))
        quiz = [
            _make_chord_drill(10, *rng.choice([(l, m) for l, _s, m, _r in _STAGE0_TRIADS])),
            _make_chord_drill(11, *rng.choice([(l, m) for l, _s, m, _r in _STAGE0_TRIADS])),
        ]
        _lbl, _sym, _ms, _lh = rng.choice(_STAGE0_TRIADS)
        quiz.append(_make_ear_choice(
            10,
            "听辨这个三和弦是大三还是小三？",
            "大三更明亮开阔，小三更柔和内敛",
            [_ms],
            "min" if _sym.endswith("m") else "maj",
            [{"value": "maj", "label": "大三和弦"}, {"value": "min", "label": "小三和弦"}],
        ))

    elif uid == "0.10":
        grand_pool = [48, 53, 55, 60, 64, 67, 71, 72, 76]
        for i, m in enumerate(rng.sample(grand_pool, 3)):
            drills.append(_make_staff_drill(i, m, clef="bass" if m < 60 else "treble"))
        for i, (lbl, _sym, ms, _lh) in enumerate(rng.sample(_STAGE0_TRIADS, 2)):
            drills.append(_make_chord_drill(i, lbl, ms))
        for i in range(2):
            a = rng.choice([60, 62, 64, 65])
            drills.append(_make_ear_interval(i, a, a + rng.choice(_STAGE0_INTERVALS)))
        drills.append(_make_ear_melody(0, rng.sample([60, 62, 64, 65, 67, 69], 4)))
        drills.append(_make_ear_rhythm(0, rng.choice([[0.0, 1.0, 1.5, 2.0, 3.0], [0.0, 0.5, 1.0, 2.0, 3.0]]), bpm=bpm))
        quiz = [
            _make_staff_drill(10, rng.choice([48, 53, 55]), "bass"),
            _make_staff_drill(11, rng.choice([71, 72, 74, 76]), "treble"),
            _make_chord_drill(10, *rng.choice([(l, m) for l, _s, m, _r in _STAGE0_TRIADS])),
            _make_ear_interval(10, 60, 60 + rng.choice(_STAGE0_INTERVALS)),
            _make_ear_melody(10, rng.sample([60, 62, 64, 67], 4)),
        ]

    else:  # 0.exam
        grand_pool = [48, 50, 53, 55, 60, 62, 64, 67, 71, 72, 76]
        for i, m in enumerate(rng.sample(grand_pool, 4)):
            drills.append(_make_staff_drill(i, m, clef="bass" if m < 60 else "treble"))
        drills.append(_make_note_drill(20, rng.choice([61, 63, 66, 68, 70]), is_core=True))
        for i, (lbl, _sym, ms, _lh) in enumerate(rng.sample(_STAGE0_TRIADS, 2)):
            drills.append(_make_chord_drill(i, lbl, ms))
        drills.append(_make_ear_interval(0, 60, 60 + rng.choice(_STAGE0_INTERVALS)))
        drills.append(_make_ear_rhythm(0, rng.choice([[0.0, 1.5, 2.0, 3.0], [0.0, 0.5, 2.0, 3.0]]), bpm=bpm))
        drills.append(_make_ear_melody(0, rng.sample([60, 62, 64, 65, 67], 4)))
        quiz = [
            _make_staff_drill(10, rng.choice([48, 53, 55]), "bass"),
            _make_staff_drill(11, rng.choice([69, 71, 72, 76]), "treble"),
            _make_note_drill(12, rng.choice([61, 63, 66, 68, 70]), is_core=True),
            _make_chord_drill(10, *rng.choice([(l, m) for l, _s, m, _r in _STAGE0_TRIADS])),
            _make_ear_interval(10, 62, 62 + rng.choice(_STAGE0_INTERVALS)),
            _make_ear_rhythm(10, [0.0, 1.5, 2.0, 3.0], bpm=bpm),
            _make_ear_melody(10, rng.sample([60, 62, 64, 67, 69], 4)),
        ]

    return drills, quiz


def generate_dynamic_theory_session(
    unit_id: str,
    weak_items: list[dict] | None = None,
    seed: int | None = None,
    *,
    design_brief: dict[str, Any] | None = None,
) -> dict:
    """动态随机生成乐理与练耳练习/小测题库（支持 Stage 0 全 11 单元与可选 AI 设计单）。"""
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
        rule = STAGE0_MUSIC_RULES.get(uid, STAGE0_MUSIC_RULES["0.1"])
        hints = _extract_design_hints(rule, design_brief, rng)
        drills, quiz = _build_stage0_theory(uid, rng, hints["bpm"])
        title_text = hints["title"] or f"Unit {uid} · {rule['title']}"
    else:
        # Stage 1–4 动态随机题库
        from .music_stages import _make_ear_choice
        title_text = f"Unit {uid} · {meta['title']}"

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

        # 按阶段过滤并动态随机化练耳选择题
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
        "title": title_text,
        "concept_cards": concepts,
        "drills": warmup + drills,
        "quiz": quiz,
        "seed": used_seed,
        "auto_generated_phases": ["drills", "quiz"],
    }
