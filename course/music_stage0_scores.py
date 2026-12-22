# -*- coding: utf-8 -*-
"""程序化生成 Stage 0 严格 C 大调（零黑键）启蒙教学 MuseScore（.mscx）乐谱。"""

from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

_DEFAULT_SCORES_DIR = Path(__file__).resolve().parent.parent / "defaults" / "music_library" / "scores"

# C 大调自然音级对应的 MuseScore Tonal Pitch Class（五度圈位置，C=14）
_C_MAJOR_TPC: dict[int, int] = {
    0: 14,   # C
    2: 16,   # D
    4: 18,   # E
    5: 13,   # F
    7: 15,   # G
    9: 17,   # A
    11: 19,  # B
}

_DUR_BEATS: dict[str, float] = {
    "whole": 4.0,
    "half": 2.0,
    "quarter": 1.0,
    "eighth": 0.5,
}

# 音符/休止符事件：(midi 或 None 表示休止符, durationType, dots)
ScoreEvent = tuple[int | None, str, int]


def _ev_beats(event: ScoreEvent, sig_n: int, sig_d: int) -> float:
    _, dtype, dots = event
    if dtype == "measure":
        return float(sig_n) * (4.0 / sig_d)
    base = _DUR_BEATS[dtype]
    if dots == 1:
        base *= 1.5
    elif dots == 2:
        base *= 1.75
    return base


def _validate_piece(spec: dict) -> None:
    sig_n, sig_d = spec["time_sig"]
    bar_beats = float(sig_n) * (4.0 / sig_d)
    rh_bars = spec["rh"]
    lh_bars = spec["lh"]
    if len(rh_bars) != len(lh_bars):
        raise ValueError(f"{spec['file']}: 右手与左手小节数不一致")
    if len(rh_bars) != spec["bars"]:
        raise ValueError(f"{spec['file']}: 预期 {spec['bars']} 小节，实际 {len(rh_bars)} 小节")
    for hand_name, bars in (("RH", rh_bars), ("LH", lh_bars)):
        for bar_idx, events in enumerate(bars, start=1):
            total = 0.0
            for ev in events:
                midi, dtype, dots = ev
                if midi is not None:
                    if not isinstance(midi, int) or (midi % 12) not in _C_MAJOR_TPC:
                        raise ValueError(f"{spec['file']} {hand_name} 第 {bar_idx} 小节出现非 C 大调黑键音高: {midi}")
                if dots not in (0, 1, 2):
                    raise ValueError(f"{spec['file']} {hand_name} 第 {bar_idx} 小节非法附点数: {dots}")
                total += _ev_beats(ev, sig_n, sig_d)
            if abs(total - bar_beats) > 1e-6:
                raise ValueError(
                    f"{spec['file']} {hand_name} 第 {bar_idx} 小节拍数 {total} != {bar_beats}"
                )


def _n(midi: int, dtype: str = "quarter", dots: int = 0) -> ScoreEvent:
    return (midi, dtype, dots)


def _r(dtype: str = "quarter", dots: int = 0) -> ScoreEvent:
    return (None, dtype, dots)


def _rest_full(sig_n: int, sig_d: int) -> list[ScoreEvent]:
    return [_r("measure")]


# 常用 MIDI 音高常量（全部为白键）
C2, D2, E2, F2, G2, A2, B2 = 36, 38, 40, 41, 43, 45, 47
C3, D3, E3, F3, G3, A3, B3 = 48, 50, 52, 53, 55, 57, 59
C4, D4, E4, F4, G4, A4, B4 = 60, 62, 64, 65, 67, 69, 71
C5, D5, E5, F5, G5 = 72, 74, 76, 77, 79


STAGE0_SCORE_SPECS: list[dict] = [
    {
        "file": "s0_beyer_no12.mscx",
        "title": "Five-Finger Study (Beyer Style)",
        "composer": "Ferdinand Beyer (Style)",
        "time_sig": (4, 4),
        "bpm": 64,
        "bars": 8,
        # 拜厄 Op.101 风格五指位双手交替练习（C4–G4 / C3–G3）
        "rh": [
            [_n(C4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter"), _n(F4, "quarter")],
            [_n(G4, "half"), _n(E4, "half")],
            _rest_full(4, 4),
            _rest_full(4, 4),
            [_n(G4, "quarter"), _n(F4, "quarter"), _n(E4, "quarter"), _n(D4, "quarter")],
            _rest_full(4, 4),
            [_n(E4, "half"), _n(D4, "half")],
            [_n(C4, "whole")],
        ],
        "lh": [
            _rest_full(4, 4),
            _rest_full(4, 4),
            [_n(C3, "quarter"), _n(D3, "quarter"), _n(E3, "quarter"), _n(F3, "quarter")],
            [_n(G3, "half"), _n(C3, "half")],
            _rest_full(4, 4),
            [_n(G3, "quarter"), _n(F3, "quarter"), _n(E3, "quarter"), _n(D3, "quarter")],
            [_n(C3, "half"), _n(G3, "half")],
            [_n(C3, "whole")],
        ],
    },
    {
        "file": "s0_czerny_599_no1.mscx",
        "title": "First Steps in C (Czerny Op.599 Style)",
        "composer": "Carl Czerny (Style)",
        "time_sig": (4, 4),
        "bpm": 66,
        "bars": 8,
        # 车尔尼 Op.599 No.1 风格：左手全音符低音支点 + 右手 C4–G4 级进与八分音符衔接
        "rh": [
            [_n(C4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter"), _n(F4, "quarter")],
            [_n(G4, "half"), _n(D4, "half")],
            [_n(E4, "quarter"), _n(F4, "quarter"), _n(G4, "quarter"), _n(E4, "quarter")],
            [_n(D4, "quarter"), _n(E4, "quarter"), _n(D4, "half")],
            [_n(F4, "quarter"), _n(E4, "eighth"), _n(F4, "eighth"), _n(G4, "quarter"), _n(F4, "quarter")],
            [_n(E4, "quarter"), _n(D4, "eighth"), _n(E4, "eighth"), _n(C4, "half")],
            [_n(D4, "quarter"), _n(E4, "quarter"), _n(F4, "quarter"), _n(D4, "quarter")],
            [_n(C4, "whole")],
        ],
        "lh": [
            [_n(C3, "whole")],
            [_n(G2, "whole")],
            [_n(C3, "whole")],
            [_n(G2, "whole")],
            [_n(F2, "whole")],
            [_n(C3, "whole")],
            [_n(G2, "whole")],
            [_n(C3, "whole")],
        ],
    },
    {
        "file": "s0_bartok_micro_mirror.mscx",
        "title": "Mirror Steps (Bartok Mikrokosmos Style)",
        "composer": "Bela Bartok (Style)",
        "time_sig": (4, 4),
        "bpm": 62,
        "bars": 8,
        # 巴托克《小宇宙》Vol.1 风格：前四小节反向镜像，后四小节同向级进与反向收束
        "rh": [
            [_n(C4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter"), _n(F4, "quarter")],
            [_n(G4, "half"), _n(E4, "half")],
            [_n(F4, "quarter"), _n(E4, "quarter"), _n(D4, "quarter"), _n(C4, "quarter")],
            [_n(D4, "half"), _n(E4, "half")],
            [_n(C4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter"), _n(G4, "quarter")],
            [_n(F4, "quarter"), _n(E4, "quarter"), _n(D4, "half")],
            [_n(E4, "quarter"), _n(D4, "quarter"), _n(C4, "quarter"), _n(D4, "quarter")],
            [_n(C4, "whole")],
        ],
        "lh": [
            [_n(G3, "quarter"), _n(F3, "quarter"), _n(E3, "quarter"), _n(D3, "quarter")],
            [_n(C3, "half"), _n(E3, "half")],
            [_n(D3, "quarter"), _n(E3, "quarter"), _n(F3, "quarter"), _n(G3, "quarter")],
            [_n(F3, "half"), _n(E3, "half")],
            [_n(C3, "quarter"), _n(D3, "quarter"), _n(E3, "quarter"), _n(G3, "quarter")],
            [_n(F3, "quarter"), _n(E3, "quarter"), _n(D3, "half")],
            [_n(C3, "quarter"), _n(D3, "quarter"), _n(E3, "quarter"), _n(D3, "quarter")],
            [_n(C3, "whole")],
        ],
    },
    {
        "file": "s0_bach_minuet_c_easy.mscx",
        "title": "Easy Minuet in C (Anna Magdalena Style)",
        "composer": "J. S. Bach (Style)",
        "time_sig": (3, 4),
        "bpm": 68,
        "bars": 8,
        # 巴赫《安娜·玛格达莱娜》风格 C 大调极简小步舞曲（3/4 拍）
        "rh": [
            [_n(G4, "quarter"), _n(C4, "eighth"), _n(D4, "eighth"), _n(E4, "eighth"), _n(F4, "eighth")],
            [_n(G4, "quarter"), _n(C5, "quarter"), _n(C5, "quarter")],
            [_n(A4, "quarter"), _n(F4, "eighth"), _n(G4, "eighth"), _n(A4, "eighth"), _n(B4, "eighth")],
            [_n(G4, "half"), _n(D4, "quarter")],
            [_n(F4, "quarter"), _n(G4, "eighth"), _n(F4, "eighth"), _n(E4, "eighth"), _n(D4, "eighth")],
            [_n(E4, "quarter"), _n(F4, "eighth"), _n(E4, "eighth"), _n(D4, "eighth"), _n(C4, "eighth")],
            [_n(D4, "quarter"), _n(F4, "eighth"), _n(E4, "eighth"), _n(D4, "quarter")],
            [_n(C4, "half"), _r("quarter")],
        ],
        "lh": [
            [_n(C3, "half"), _n(E3, "quarter")],
            [_n(E3, "half"), _n(C3, "quarter")],
            [_n(F2, "half"), _n(A2, "quarter")],
            [_n(G2, "half"), _r("quarter")],
            [_n(D3, "half"), _n(G2, "quarter")],
            [_n(C3, "half"), _n(E3, "quarter")],
            [_n(F2, "quarter"), _n(G2, "half")],
            [_n(C3, "half"), _r("quarter")],
        ],
    },
    {
        "file": "s0_ode_to_joy_hands.mscx",
        "title": "Ode to Joy (C Major Beginner Edition)",
        "composer": "Ludwig van Beethoven",
        "time_sig": (4, 4),
        "bpm": 72,
        "bars": 16,
        # 贝多芬《欢乐颂》C 大调 16 小节双手启蒙版（第 4/8/16 小节准确附点四分+八分）
        "rh": [
            [_n(E4, "quarter"), _n(E4, "quarter"), _n(F4, "quarter"), _n(G4, "quarter")],
            [_n(G4, "quarter"), _n(F4, "quarter"), _n(E4, "quarter"), _n(D4, "quarter")],
            [_n(C4, "quarter"), _n(C4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter")],
            [_n(E4, "quarter", 1), _n(D4, "eighth"), _n(D4, "half")],
            [_n(E4, "quarter"), _n(E4, "quarter"), _n(F4, "quarter"), _n(G4, "quarter")],
            [_n(G4, "quarter"), _n(F4, "quarter"), _n(E4, "quarter"), _n(D4, "quarter")],
            [_n(C4, "quarter"), _n(C4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter")],
            [_n(D4, "quarter", 1), _n(C4, "eighth"), _n(C4, "half")],
            [_n(D4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter"), _n(C4, "quarter")],
            [_n(D4, "quarter"), _n(E4, "eighth"), _n(F4, "eighth"), _n(E4, "quarter"), _n(C4, "quarter")],
            [_n(D4, "quarter"), _n(E4, "eighth"), _n(F4, "eighth"), _n(E4, "quarter"), _n(D4, "quarter")],
            [_n(C4, "quarter"), _n(D4, "quarter"), _n(G3, "half")],
            [_n(E4, "quarter"), _n(E4, "quarter"), _n(F4, "quarter"), _n(G4, "quarter")],
            [_n(G4, "quarter"), _n(F4, "quarter"), _n(E4, "quarter"), _n(D4, "quarter")],
            [_n(C4, "quarter"), _n(C4, "quarter"), _n(D4, "quarter"), _n(E4, "quarter")],
            [_n(D4, "quarter", 1), _n(C4, "eighth"), _n(C4, "half")],
        ],
        "lh": [
            [_n(C3, "whole")],
            [_n(G2, "whole")],
            [_n(C3, "whole")],
            [_n(G2, "whole")],
            [_n(C3, "whole")],
            [_n(G2, "whole")],
            [_n(C3, "whole")],
            [_n(G2, "half"), _n(C3, "half")],
            [_n(G2, "whole")],
            [_n(G2, "half"), _n(C3, "half")],
            [_n(F2, "half"), _n(G2, "half")],
            [_n(C3, "half"), _n(G2, "half")],
            [_n(C3, "whole")],
            [_n(G2, "whole")],
            [_n(C3, "half"), _n(F2, "half")],
            [_n(G2, "half"), _n(C3, "half")],
        ],
    },
]


def _append_sub(_parent: ET.Element, _tag: str, _text: str | None = None, **attrib: str) -> ET.Element:
    elem = ET.SubElement(_parent, _tag, attrib)
    if _text is not None:
        elem.text = _text
    return elem


def _build_measure(
    events: list[ScoreEvent],
    sig_n: int,
    sig_d: int,
    *,
    is_first: bool,
    bpm: int | None = None,
) -> ET.Element:
    meas = ET.Element("Measure")
    voice = _append_sub(meas, "voice")
    if is_first:
        ks = _append_sub(voice, "KeySig")
        _append_sub(ks, "accidental", "0")
        ts = _append_sub(voice, "TimeSig")
        _append_sub(ts, "sigN", str(sig_n))
        _append_sub(ts, "sigD", str(sig_d))
        if bpm is not None:
            tp = _append_sub(voice, "Tempo")
            _append_sub(tp, "tempo", f"{bpm / 60.0:.6f}")
            _append_sub(tp, "text", f"Quarter = {bpm}")

    for midi, dtype, dots in events:
        if midi is None:
            rest = _append_sub(voice, "Rest")
            if dots:
                _append_sub(rest, "dots", str(dots))
            _append_sub(rest, "durationType", dtype)
            if dtype == "measure":
                _append_sub(rest, "duration", f"{sig_n}/{sig_d}")
        else:
            chord = _append_sub(voice, "Chord")
            if dots:
                _append_sub(chord, "dots", str(dots))
            _append_sub(chord, "durationType", dtype)
            note = _append_sub(chord, "Note")
            _append_sub(note, "pitch", str(midi))
            _append_sub(note, "tpc", str(_C_MAJOR_TPC[midi % 12]))
    return meas


def build_mscx_tree(spec: dict) -> ET.ElementTree:
    """根据曲目定义生成 MuseScore 3.02 兼容的双谱表 .mscx XML 树。"""
    _validate_piece(spec)
    sig_n, sig_d = spec["time_sig"]

    root = ET.Element("museScore", {"version": "3.02"})
    _append_sub(root, "programVersion", "3.6.2")
    score = _append_sub(root, "Score")
    _append_sub(score, "LayerTag", id="0", tag="default")
    _append_sub(score, "currentLayer", "0")
    _append_sub(score, "Division", "480")

    _append_sub(score, "metaTag", spec["composer"], name="composer")
    _append_sub(score, "metaTag", spec["title"], name="workTitle")

    part = _append_sub(score, "Part")
    p_s1 = _append_sub(part, "Staff", id="1")
    _append_sub(p_s1, "StaffType", group="pitched")
    _append_sub(p_s1, "bracket", type="1", span="2", col="0")
    _append_sub(p_s1, "barLineSpan", "1")
    p_s2 = _append_sub(part, "Staff", id="2")
    _append_sub(p_s2, "StaffType", group="pitched")
    _append_sub(p_s2, "defaultClef", "F")
    _append_sub(part, "trackName", "Piano")
    inst = _append_sub(part, "Instrument", id="piano")
    _append_sub(inst, "longName", "Piano")
    _append_sub(inst, "shortName", "Pno.")
    _append_sub(inst, "trackName", "Piano")
    _append_sub(inst, "instrumentId", "keyboard.piano")
    _append_sub(inst, "clef", "F", staff="2")
    chan = _append_sub(inst, "Channel")
    _append_sub(chan, "program", value="0")
    _append_sub(chan, "synti", "Fluid")

    staff1 = _append_sub(score, "Staff", id="1")
    vbox = _append_sub(staff1, "VBox")
    _append_sub(vbox, "height", "10")
    t1 = _append_sub(vbox, "Text")
    _append_sub(t1, "style", "Title")
    _append_sub(t1, "text", spec["title"])
    t2 = _append_sub(vbox, "Text")
    _append_sub(t2, "style", "Composer")
    _append_sub(t2, "text", spec["composer"])

    for idx, events in enumerate(spec["rh"]):
        staff1.append(_build_measure(events, sig_n, sig_d, is_first=(idx == 0), bpm=spec["bpm"]))

    staff2 = _append_sub(score, "Staff", id="2")
    for idx, events in enumerate(spec["lh"]):
        staff2.append(_build_measure(events, sig_n, sig_d, is_first=(idx == 0)))

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    return tree


def generate_all_stage0_scores(output_dir: Path | None = None) -> list[Path]:
    """生成全部 5 首 Stage 0 .mscx 乐谱并返回写入的文件路径列表。"""
    target_dir = Path(output_dir) if output_dir is not None else _DEFAULT_SCORES_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for spec in STAGE0_SCORE_SPECS:
        out_path = target_dir / spec["file"]
        tree = build_mscx_tree(spec)
        tree.write(out_path, encoding="UTF-8", xml_declaration=True)
        written.append(out_path)
    return written


if __name__ == "__main__":
    paths = generate_all_stage0_scores()
    for p in paths:
        print(f"Generated: {p}")
