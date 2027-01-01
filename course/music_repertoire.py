# -*- coding: utf-8 -*-
"""从 OIT 内置公有领域乐谱库（defaults/music_library/scores/*.mscx）解析真实名曲片段，作为 Stage 0–4 娱乐曲目。"""

from __future__ import annotations

import copy
from pathlib import Path
import xml.etree.ElementTree as ET

_SCORES_DIR = Path(__file__).resolve().parent.parent / "defaults" / "music_library" / "scores"

_DUR_BEATS = {
    "long": 16.0,
    "breve": 8.0,
    "whole": 4.0,
    "half": 2.0,
    "quarter": 1.0,
    "eighth": 0.5,
    "16th": 0.25,
    "32nd": 0.125,
    "64th": 0.0625,
}

_SIMPLIFY_LABELS = {
    "melody_only": "单手旋律版",
    "melody_plus_bass": "旋律+低音简化版",
    "full": "原谱双手版",
}

STAGE_REPERTOIRE: dict[int, list[dict]] = {
    0: [
        {"id": "s0-beyer-no12", "file": "s0_beyer_no12.mscx", "title": "Five-Finger Study (Beyer Style)", "title_zh": "拜厄风格五指位练习", "composer": "Ferdinand Beyer 风格", "stage": 0, "simplify": "full", "bpm": 64, "tips": "C 大调五指位双手交替练习，保持手腕放松、左右手接力拍点均匀。"},
        {"id": "s0-czerny-599-no1", "file": "s0_czerny_599_no1.mscx", "title": "First Steps in C (Czerny Op.599 Style)", "title_zh": "车尔尼 Op.599 风格入门曲", "composer": "Carl Czerny 风格", "stage": 0, "simplify": "full", "bpm": 66, "tips": "左手稳住全音符低音支点，右手在 C4–G4 五指位内平稳走位并衔接八分音符。"},
        {"id": "s0-bartok-micro-mirror", "file": "s0_bartok_micro_mirror.mscx", "title": "Mirror Steps (Bartók Mikrokosmos Style)", "title_zh": "巴托克风格双手镜像级进", "composer": "Béla Bartók 风格", "stage": 0, "simplify": "full", "bpm": 62, "tips": "先体会前四小节双手反向镜像级进，再过渡到后四小节同向级进与八度收束。"},
        {"id": "s0-bach-minuet-c-easy", "file": "s0_bach_minuet_c_easy.mscx", "title": "Easy Minuet in C (Anna Magdalena Style)", "title_zh": "巴赫风格 C 大调极简小步舞曲", "composer": "J. S. Bach 风格", "stage": 0, "simplify": "full", "bpm": 68, "tips": "3/4 拍三拍子律动，第 1 拍重心略沉、第 2–3 拍轻巧流动，左手稳稳托住低音。"},
        {"id": "s0-ode-to-joy-hands", "file": "s0_ode_to_joy_hands.mscx", "title": "Ode to Joy (C Major Beginner Edition)", "title_zh": "欢乐颂（双手启蒙版）", "composer": "Ludwig van Beethoven", "stage": 0, "simplify": "full", "bpm": 72, "tips": "完整 16 小节双手 C 大调版，留意第 4、8、16 小节附点四分音符与八分音符的换拍。"},
    ],
    1: [
        {"id": "brahms-wiegenlied", "file": "brahms_wiegenlied.mscx", "title": "Wiegenlied", "title_zh": "摇篮曲", "composer": "Johannes Brahms", "stage": 1, "simplify": "melody_only", "bpm": 66, "tips": "放松手腕，跟着熟悉的摇篮曲旋律轻轻走。"},
        {"id": "schumann-kinderszenen-01-s1", "file": "schumann_kinderszenen_01.mscx", "title": "Von fremden Ländern und Menschen", "title_zh": "异国与异乡的人们", "composer": "Robert Schumann", "stage": 1, "simplify": "melody_plus_bass", "bpm": 70, "tips": "旋律+低音双手简化版，左手稳住低音线条。"},
        {"id": "schumann-kinderszenen-04", "file": "schumann_kinderszenen_04.mscx", "title": "Bittendes Kind", "title_zh": "孩子的请求", "composer": "Robert Schumann", "stage": 1, "simplify": "melody_plus_bass", "bpm": 72, "tips": "短小精致的两手对话，感受温柔的发问感。"},
        {"id": "grieg-lyric-op12-no2", "file": "grieg_lyric_op12_no2_waltz.mscx", "title": "Vals", "title_zh": "圆舞曲", "composer": "Edvard Grieg", "stage": 1, "simplify": "melody_plus_bass", "bpm": 74, "tips": "3/4 拍轻快舞曲，左手第 1 拍轻巧点低音。"},
        {"id": "mozart-k545-1", "file": "mozart_k545_1.mscx", "title": "Allegro (Sonata K. 545)", "title_zh": "C大调奏鸣曲 K.545 第一乐章", "composer": "Wolfgang Amadeus Mozart", "stage": 1, "simplify": "melody_plus_bass", "bpm": 76, "tips": "莫扎特最经典的 C 大调主题，左手保留了低音骨架。"},
    ],
    2: [
        {"id": "schumann-kinderszenen-01", "file": "schumann_kinderszenen_01.mscx", "title": "Von fremden Ländern und Menschen", "title_zh": "异国与异乡的人们", "composer": "Robert Schumann", "stage": 2, "simplify": "melody_only", "bpm": 68, "tips": "提取了主旋律单手版，先把歌唱感找出来。"},
        {"id": "grieg-lyric-op12-no1", "file": "grieg_lyric_op12_no1_arietta.mscx", "title": "Arietta", "title_zh": "小咏叹调", "composer": "Edvard Grieg", "stage": 2, "simplify": "melody_only", "bpm": 68, "tips": "挪威抒情小品开篇曲，单手慢速感受呼吸。"},
        {"id": "schumann-kinderszenen-05", "file": "schumann_kinderszenen_05.mscx", "title": "Glückes genug", "title_zh": "心满意足", "composer": "Robert Schumann", "stage": 2, "simplify": "melody_plus_bass", "bpm": 76, "tips": "明朗欢快的附点节奏，体会双手节奏咬合。"},
        {"id": "schumann-kinderszenen-08", "file": "schumann_kinderszenen_08.mscx", "title": "Am Kamin", "title_zh": "炉边", "composer": "Robert Schumann", "stage": 2, "simplify": "melody_plus_bass", "bpm": 76, "tips": "暖色调小品，注意右手声部的柔和连贯。"},
        {"id": "tchaikovsky-seasons-january", "file": "tchaikovsky_seasons_january.mscx", "title": "By the Fireside", "title_zh": "四季·一月 炉边", "composer": "Pyotr Ilyich Tchaikovsky", "stage": 2, "simplify": "melody_plus_bass", "bpm": 76, "tips": "柴可夫斯基的冬夜炉火，慢速也能弹出浓郁氛围。"},
        {"id": "mozart-k331-2", "file": "mozart_k331_2_menuetto.mscx", "title": "Menuetto (Sonata K. 331)", "title_zh": "A大调奏鸣曲 小步舞曲", "composer": "Wolfgang Amadeus Mozart", "stage": 2, "simplify": "melody_plus_bass", "bpm": 78, "tips": "三升降号调性实战，端庄优雅的古典舞步。"},
    ],
    3: [
        {"id": "schumann-kinderszenen-07", "file": "schumann_kinderszenen_07.mscx", "title": "Träumerei", "title_zh": "梦幻曲", "composer": "Robert Schumann", "stage": 3, "simplify": "full", "bpm": 72, "tips": "原谱双手织体，慢练体会多声部歌唱性长线条。"},
        {"id": "debussy-bergamasque-03", "file": "debussy_suite_bergamasque_03.mscx", "title": "Clair de lune", "title_zh": "月光", "composer": "Claude Debussy", "stage": 3, "simplify": "full", "bpm": 68, "tips": "德彪西月光开篇，可以把速度拉低到 60% 慢慢品味和声。"},
        {"id": "tchaikovsky-seasons-october", "file": "tchaikovsky_seasons_october.mscx", "title": "Autumn Song", "title_zh": "四季·十月 秋之歌", "composer": "Pyotr Ilyich Tchaikovsky", "stage": 3, "simplify": "full", "bpm": 74, "tips": "深情叹息动机，右手略突出、左手柔和衬托。"},
        {"id": "mozart-k310-2", "file": "mozart_k310_2.mscx", "title": "Andante con espressione (K. 310)", "title_zh": "a小调奏鸣曲 K.310 第二乐章", "composer": "Wolfgang Amadeus Mozart", "stage": 3, "simplify": "full", "bpm": 76, "tips": "古典抒情慢板，感受精致装饰与声部平衡。"},
    ],
    4: [
        {"id": "mozart-k331-3", "file": "mozart_k331_3_turkish_march.mscx", "title": "Alla Turca (K. 331)", "title_zh": "土耳其进行曲", "composer": "Wolfgang Amadeus Mozart", "stage": 4, "simplify": "full", "bpm": 88, "tips": "先用 60%–75% 速度把颗粒感弹干净，再逐步提速。"},
        {"id": "debussy-bergamasque-01", "file": "debussy_suite_bergamasque_01.mscx", "title": "Prélude", "title_zh": "贝加莫组曲·前奏曲", "composer": "Claude Debussy", "stage": 4, "simplify": "full", "bpm": 84, "tips": "流动的印象派和声色彩，注意声部层次。"},
        {"id": "grieg-lyric-op43-no6", "file": "grieg_lyric_op43_no6_to_spring.mscx", "title": "Til varen", "title_zh": "致春天", "composer": "Edvard Grieg", "stage": 4, "simplify": "full", "bpm": 82, "tips": "宽广流动的左手琶音配合右手歌唱长旋律。"},
        {"id": "liszt-pelerinage-160-no4", "file": "liszt_pelerinage_160_04_au_bord_dune_source.mscx", "title": "Au bord d'une source", "title_zh": "泉水边", "composer": "Franz Liszt", "stage": 4, "simplify": "full", "bpm": 86, "tips": "李斯特诗意音画，分段慢练感受清泉般的触键。"},
    ],
}


def _find_piece(piece_id: str) -> dict | None:
    for items in STAGE_REPERTOIRE.values():
        for it in items:
            if it["id"] == piece_id:
                return it
    return None


def list_stage_repertoire(stage: int | None = None) -> list[dict]:
    if stage is not None:
        items = STAGE_REPERTOIRE.get(int(stage), [])
        return [dict(x, simplify_label=_SIMPLIFY_LABELS.get(x["simplify"], x["simplify"])) for x in items]
    out: list[dict] = []
    for st in sorted(STAGE_REPERTOIRE):
        for x in STAGE_REPERTOIRE[st]:
            out.append(dict(x, simplify_label=_SIMPLIFY_LABELS.get(x["simplify"], x["simplify"])))
    return out


def _chord_dur_beats(elem: ET.Element, measure_beats: float, tuplet_ratio: float) -> float:
    dtype = (elem.findtext("durationType") or "quarter").strip().lower()
    if dtype == "measure":
        base = measure_beats
    else:
        base = _DUR_BEATS.get(dtype, 1.0)
    dots = int(elem.findtext("dots") or "0")
    if dots == 1:
        base *= 1.5
    elif dots == 2:
        base *= 1.75
    return base * tuplet_ratio


def _parse_staff_measures(staff_elem: ET.Element, hand: str, start_measure: int, num_measures: int) -> tuple[list[dict], str, int]:
    measures = staff_elem.findall("Measure")
    total_measures = len(measures)
    end_measure = min(total_measures, start_measure + num_measures - 1)
    sig_n, sig_d = 4, 4
    first_sig = None
    notes: list[dict] = []
    measure_beat_origin = 0.0

    for m_idx, meas in enumerate(measures, start=1):
        # 检查拍号变更
        for ts in meas.findall(".//TimeSig"):
            try:
                sig_n = int(ts.findtext("sigN") or sig_n)
                sig_d = int(ts.findtext("sigD") or sig_d)
            except Exception:
                pass
        measure_beats = float(sig_n) * (4.0 / max(1, sig_d))
        actual_measure_beats = measure_beats
        len_attr = meas.attrib.get("len")
        if len_attr and "/" in len_attr:
            try:
                ln_s, ld_s = len_attr.split("/", 1)
                ln_v, ld_v = float(ln_s), float(ld_s)
                if ln_v > 0 and ld_v > 0:
                    actual_measure_beats = ln_v * (4.0 / ld_v)
            except Exception:
                actual_measure_beats = measure_beats
        if m_idx == start_measure and first_sig is None:
            first_sig = f"{sig_n}/{sig_d}"

        if m_idx > end_measure:
            break
        if m_idx < start_measure:
            continue

        voices = meas.findall("voice")
        if not voices:
            voices = [meas]

        for voice in voices:
            cursor = measure_beat_origin
            tuplet_ratio = 1.0
            for child in voice:
                tag = child.tag
                if tag == "Tuplet":
                    try:
                        norm = float(child.findtext("normalNotes") or 2)
                        act = float(child.findtext("actualNotes") or 3)
                        if act > 0:
                            tuplet_ratio = norm / act
                    except Exception:
                        tuplet_ratio = 1.0
                elif tag == "endTuplet":
                    tuplet_ratio = 1.0
                elif tag == "Rest":
                    cursor += _chord_dur_beats(child, actual_measure_beats, tuplet_ratio)
                elif tag == "Chord":
                    if child.find("acciaccatura") is not None or child.find("appoggiatura") is not None:
                        continue
                    dur = _chord_dur_beats(child, actual_measure_beats, tuplet_ratio)
                    for note_el in child.findall("Note"):
                        p_txt = note_el.findtext("pitch")
                        if p_txt is None:
                            continue
                        try:
                            midi = int(p_txt)
                        except ValueError:
                            continue
                        # 连音线延续音符：将延音时值累加到前一相连同音高音符，不生成重复击键
                        is_tied_cont = False
                        for sp in note_el.findall("Spanner"):
                            if sp.attrib.get("type") == "Tie" and sp.find("prev") is not None:
                                is_tied_cont = True
                                break
                        if is_tied_cont:
                            for prev_n in reversed(notes):
                                if prev_n["midi"] == midi and prev_n["hand"] == hand:
                                    prev_n["dur"] = round(float(prev_n["dur"]) + dur, 4)
                                    break
                            continue
                        notes.append({
                            "midi": midi,
                            "beat": round(cursor, 4),
                            "measure": m_idx,
                            "dur": round(dur, 4),
                            "hand": hand,
                        })
                    cursor += dur

        measure_beat_origin += actual_measure_beats

    return notes, (first_sig or f"{sig_n}/{sig_d}"), total_measures


def extract_mscx_excerpt(
    mscx_path: str | Path,
    start_measure: int = 1,
    num_measures: int = 8,
    simplify: str = "full",
) -> dict:
    """解析 .mscx 乐谱片段并按 Stage 难度简化织体。"""
    tree = ET.parse(str(mscx_path))
    root = tree.getroot()
    score = root.find("Score") if root.tag != "Score" else root
    if score is None:
        score = root
    staves = [s for s in score.findall("Staff") if s.findall("Measure")]
    if not staves:
        return {"notes": [], "time_sig": "4/4", "total_measures": 0, "start_measure": 1, "end_measure": 1, "clef": "treble"}

    start_m = max(1, int(start_measure))
    num_m = max(1, int(num_measures))

    if len(staves) >= 3:
        # 声乐+钢琴谱（如 Brahms 摇篮曲）：Staff 1=主旋律，Staff 2/3=钢琴右手/左手
        rh_staff = staves[0] if simplify in ("melody_only", "melody_plus_bass") else staves[1]
        lh_staff = None if simplify == "melody_only" else staves[2]
    elif len(staves) == 2:
        rh_staff = staves[0]
        lh_staff = None if simplify == "melody_only" else staves[1]
    else:
        rh_staff = staves[0]
        lh_staff = None

    rh_notes, time_sig, total_m = _parse_staff_measures(rh_staff, "R", start_m, num_m)
    lh_notes: list[dict] = []
    if lh_staff is not None:
        lh_notes, _, _ = _parse_staff_measures(lh_staff, "L", start_m, num_m)

    # 按拍点简化织体
    if simplify == "melody_only":
        by_beat: dict[float, list[dict]] = {}
        for n in rh_notes:
            by_beat.setdefault(round(n["beat"], 3), []).append(n)
        final_notes = [max(grp, key=lambda x: x["midi"]) for _, grp in sorted(by_beat.items())]
        clef = "treble"
    elif simplify == "melody_plus_bass":
        rh_b: dict[float, list[dict]] = {}
        lh_b: dict[float, list[dict]] = {}
        for n in rh_notes:
            rh_b.setdefault(round(n["beat"], 3), []).append(n)
        for n in lh_notes:
            lh_b.setdefault(round(n["beat"], 3), []).append(n)
        final_notes = [max(grp, key=lambda x: x["midi"]) for _, grp in sorted(rh_b.items())]
        final_notes.extend(min(grp, key=lambda x: x["midi"]) for _, grp in sorted(lh_b.items()))
        final_notes.sort(key=lambda x: (x["beat"], x["midi"]))
        clef = "grand"
    else:
        rh_b = {}
        lh_b = {}
        for n in rh_notes:
            rh_b.setdefault(round(n["beat"], 3), []).append(n)
        for n in lh_notes:
            lh_b.setdefault(round(n["beat"], 3), []).append(n)
        final_notes = []
        for _, grp in sorted(rh_b.items()):
            final_notes.extend(sorted(grp, key=lambda x: -x["midi"])[:3])
        for _, grp in sorted(lh_b.items()):
            final_notes.extend(sorted(grp, key=lambda x: x["midi"])[:3])
        final_notes.sort(key=lambda x: (x["beat"], x["midi"]))
        clef = "grand" if lh_notes else "treble"

    # 常规谱面只需拍位；弱起、变拍等无法按首拍号推算的位置才额外保留原谱小节号。
    from .music_grader import _beats_per_measure
    meter = _beats_per_measure(time_sig)
    for note in final_notes:
        if note["measure"] == start_m + int(note["beat"] // meter):
            del note["measure"]
    end_m = min(total_m, start_m + num_m - 1) if total_m else start_m
    return {
        "notes": final_notes,
        "time_sig": time_sig,
        "total_measures": total_m,
        "start_measure": start_m,
        "end_measure": end_m,
        "clef": clef,
    }


def load_repertoire_exercise(piece_id: str, start_measure: int = 1, num_measures: int = 8) -> dict | None:
    meta = _find_piece(piece_id)
    if meta is None:
        return None
    path = _SCORES_DIR / meta["file"]
    if not path.is_file():
        return None
    excerpt = extract_mscx_excerpt(path, start_measure=start_measure, num_measures=num_measures, simplify=meta["simplify"])
    return {
        "id": f"fun_{meta['id']}_m{excerpt['start_measure']}",
        "piece_id": meta["id"],
        "title": f"{meta['title_zh']}（第 {excerpt['start_measure']}–{excerpt['end_measure']} 小节）",
        "composer": meta["composer"],
        "kind": "fun",
        "simplify": meta["simplify"],
        "simplify_label": _SIMPLIFY_LABELS.get(meta["simplify"], meta["simplify"]),
        "clef": excerpt["clef"],
        "time_sig": excerpt["time_sig"],
        "target_bpm": meta["bpm"],
        "prep_sec": 5,
        "articulation": "normal",
        "tips": f"{meta['composer']} · {meta['tips']}",
        "start_measure": excerpt["start_measure"],
        "end_measure": excerpt["end_measure"],
        "total_measures": excerpt["total_measures"],
        "notes": excerpt["notes"],
    }
