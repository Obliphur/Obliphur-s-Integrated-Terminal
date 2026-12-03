"""单份原乐谱（MusicXML/MXL）与 MIDI 的结构化音乐特征解析，用于「乐曲分析 → 原曲解析」。"""

from bisect import bisect_right
from collections import Counter, defaultdict, deque
import json
import math
import os
from pathlib import Path
import struct
import xml.etree.ElementTree as ET
import zipfile

import config
from i18n import tr

MAX_SCORE_BYTES = 50 * 1024 * 1024
MAX_MIDI_EVENTS = 1_000_000

_NOTE_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
_STEP_TO_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_MAJOR_KEYS = {
    -7: "Cb major", -6: "Gb major", -5: "Db major", -4: "Ab major", -3: "Eb major", -2: "Bb major", -1: "F major",
    0: "C major", 1: "G major", 2: "D major", 3: "A major", 4: "E major", 5: "B major", 6: "F# major", 7: "C# major",
}
_MINOR_KEYS = {
    -7: "Ab minor", -6: "Eb minor", -5: "Bb minor", -4: "F minor", -3: "C minor", -2: "G minor", -1: "D minor",
    0: "A minor", 1: "E minor", 2: "B minor", 3: "F# minor", 4: "C# minor", 5: "G# minor", 6: "D# minor", 7: "A# minor",
}
# Krumhansl-Schmuckler key-finding profiles (C major / C minor)
_KS_MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
_KS_MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)
_PC_MAJOR_NAMES = ("C major", "Db major", "D major", "Eb major", "E major", "F major",
                   "F# major", "G major", "Ab major", "A major", "Bb major", "B major")
_PC_MINOR_NAMES = ("C minor", "C# minor", "D minor", "Eb minor", "E minor", "F minor",
                   "F# minor", "G minor", "Ab minor", "A minor", "Bb minor", "B minor")

_DYNAMICS_TAGS = frozenset((
    "pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff",
    "fp", "sf", "sfp", "sfpp", "sfz", "sffz", "fz", "rf", "rfz", "n",
))
_ARTICULATION_TAGS = frozenset((
    "staccato", "staccatissimo", "accent", "strong-accent", "tenuto",
    "detached-legato", "spiccato", "breath-mark", "caesura",
))
_ORNAMENT_TAGS = frozenset((
    "trill-mark", "turn", "delayed-turn", "inverted-turn", "mordent",
    "inverted-mordent", "tremolo", "schleifer",
))


class ScoreAnalyzeError(ValueError):
    """可直接展示给用户的单谱解析错误。"""


def _midi_name(pitch: int) -> str:
    p = max(0, min(127, int(pitch)))
    return f"{_NOTE_NAMES[p % 12]}{p // 12 - 1}"


def _fmt_time(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    return f"{s // 60}:{s % 60:02d}"


def _key_label(fifths: int, mode: str = "") -> str:
    f = max(-7, min(7, int(fifths)))
    m = (mode or "").strip().lower()
    if m == "minor":
        return _MINOR_KEYS[f]
    if m == "major":
        return _MAJOR_KEYS[f]
    if f == 0:
        return "C major / A minor (0)"
    acc = f"{abs(f)}#" if f > 0 else f"{abs(f)}b"
    return f"{_MAJOR_KEYS[f]} / {_MINOR_KEYS[f]} ({acc})"


def _estimate_key_from_pitches(pitch_weights: dict) -> str:
    if not pitch_weights:
        return ""
    vec = [float(pitch_weights.get(pc, 0.0)) for pc in range(12)]
    total = sum(vec)
    if total <= 0:
        return ""
    v_mean = total / 12.0
    v_norm = math.sqrt(sum((x - v_mean) ** 2 for x in vec))
    if v_norm <= 1e-9:
        return ""

    def corr(profile, shift):
        p = [profile[(i - shift) % 12] for i in range(12)]
        pm = sum(p) / 12.0
        pn = math.sqrt(sum((x - pm) ** 2 for x in p))
        if pn <= 1e-9:
            return -1.0
        return sum((vec[i] - v_mean) * (p[i] - pm) for i in range(12)) / (v_norm * pn)

    best_score, best_name = -2.0, ""
    for root in range(12):
        sc_maj = corr(_KS_MAJOR, root)
        if sc_maj > best_score:
            best_score, best_name = sc_maj, _PC_MAJOR_NAMES[root]
        sc_min = corr(_KS_MINOR, root)
        if sc_min > best_score:
            best_score, best_name = sc_min, _PC_MINOR_NAMES[root]
    return best_name


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _read_mxl_xml(path: Path) -> bytes:
    if path.stat().st_size > MAX_SCORE_BYTES:
        raise ScoreAnalyzeError(tr("乐谱文件过大，无法解析."))
    if path.suffix.lower() == ".mxl":
        try:
            with zipfile.ZipFile(path) as zf:
                root_name = ""
                if "META-INF/container.xml" in zf.namelist():
                    croot = ET.fromstring(zf.read("META-INF/container.xml"))
                    for el in croot.iter():
                        if _local(el.tag) == "rootfile" and el.attrib.get("full-path"):
                            root_name = el.attrib["full-path"]
                            break
                if root_name and root_name in zf.namelist():
                    info = zf.getinfo(root_name)
                else:
                    cands = [i for i in zf.infolist()
                             if not i.is_dir() and not i.filename.startswith("META-INF/")
                             and i.filename.lower().endswith(".xml")]
                    if not cands:
                        raise ScoreAnalyzeError(tr("压缩乐谱中未找到有效的 MusicXML 文件."))
                    info = cands[0]
                if info.file_size > MAX_SCORE_BYTES:
                    raise ScoreAnalyzeError(tr("乐谱解压后过大，无法解析."))
                return zf.read(info)
        except zipfile.BadZipFile as exc:
            raise ScoreAnalyzeError(tr("无法读取 MXL 压缩乐谱.")) from exc
    return path.read_bytes()


def analyze_musicxml_bytes(xml_bytes: bytes, *, filename: str = "", title_hint: str = "") -> dict:
    """用标准库直接解析 MusicXML，提取调性/拍号/速度/强弱/表情/踏板与分段技术特征。"""
    if not xml_bytes or len(xml_bytes) > MAX_SCORE_BYTES:
        raise ScoreAnalyzeError(tr("乐谱内容为空或超出大小限制."))
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ScoreAnalyzeError(tr("无法解析 MusicXML 乐谱文件.")) from exc

    title = title_hint.strip()
    composer = ""
    for el in root.iter():
        tag = _local(el.tag)
        text = (el.text or "").strip()
        if not text:
            continue
        if tag in ("work-title", "movement-title") and not title:
            title = text[:160]
        elif tag == "creator" and el.attrib.get("type", "").lower() in ("composer", "") and not composer:
            composer = text[:100]
    if not title and filename:
        title = Path(filename).stem.replace("_", " ").strip()[:160]

    part_names = {}
    for el in root.iter():
        if _local(el.tag) == "score-part":
            pid = el.attrib.get("id", "")
            pname = ""
            for child in el:
                if _local(child.tag) == "part-name" and (child.text or "").strip():
                    pname = (child.text or "").strip()
                    break
            if pid:
                part_names[pid] = pname or pid

    parts = [el for el in root if _local(el.tag) == "part"]
    if not parts:
        raise ScoreAnalyzeError(tr("MusicXML 中未找到乐器分谱."))

    keys = []
    time_sigs = []
    tempos = []
    all_dynamics = []
    expression_terms = {}
    pedal_events = 0
    slur_count = 0
    articulations = Counter()
    ornaments = Counter()
    fermata_measures = []
    rehearsal_measures = {}
    part_staves = {}

    measure_stats = defaultdict(lambda: {
        "pitches": [], "note_count": 0, "fast_notes": 0, "chord_max": 0,
        "leaps": [], "dynamics": [], "expressions": [], "pedal": 0,
        "ornaments": 0, "fermata": False, "voices": set(), "key": "", "meter": "", "tempo": "",
    })
    pitch_weights = defaultdict(float)
    total_notes = 0
    all_pitches = []
    max_measure_idx = 0

    for part_idx, part in enumerate(parts):
        pid = part.attrib.get("id", f"P{part_idx + 1}")
        divisions = 1
        cur_key = ""
        cur_meter = ""
        staves = 1
        prev_pitch_by_stream = {}

        measures = [el for el in part if _local(el.tag) == "measure"]
        for m_pos, measure in enumerate(measures, 1):
            num_raw = (measure.attrib.get("number") or "").strip()
            m_num = int(num_raw) if num_raw.isdigit() and int(num_raw) > 0 else m_pos
            if m_num > max_measure_idx:
                max_measure_idx = m_num
            ms = measure_stats[m_num]
            chord_size = 0
            in_chord_base_stream = None

            for child in measure:
                ctag = _local(child.tag)
                if ctag == "attributes":
                    for attr in child:
                        atag = _local(attr.tag)
                        if atag == "divisions" and (attr.text or "").strip().isdigit():
                            divisions = max(1, int(attr.text.strip()))
                        elif atag == "staves" and (attr.text or "").strip().isdigit():
                            staves = max(staves, int(attr.text.strip()))
                        elif atag == "key":
                            fifths = None
                            mode = ""
                            for kch in attr:
                                ktag = _local(kch.tag)
                                if ktag == "fifths" and (kch.text or "").strip().lstrip("-").isdigit():
                                    fifths = int(kch.text.strip())
                                elif ktag == "mode" and (kch.text or "").strip():
                                    mode = kch.text.strip()
                            if fifths is not None:
                                klab = _key_label(fifths, mode)
                                cur_key = klab
                                ms["key"] = klab
                                if part_idx == 0 and (not keys or keys[-1]["key"] != klab or keys[-1]["measure"] != m_num):
                                    keys.append({"measure": m_num, "key": klab})
                        elif atag == "time":
                            beats = beat_type = ""
                            for tch in attr:
                                ttag = _local(tch.tag)
                                if ttag == "beats" and (tch.text or "").strip():
                                    beats = tch.text.strip()
                                elif ttag == "beat-type" and (tch.text or "").strip():
                                    beat_type = tch.text.strip()
                            if beats and beat_type:
                                mlab = f"{beats}/{beat_type}"
                                cur_meter = mlab
                                ms["meter"] = mlab
                                if part_idx == 0 and (not time_sigs or time_sigs[-1]["meter"] != mlab):
                                    time_sigs.append({"measure": m_num, "meter": mlab})
                elif ctag == "direction":
                    dir_words = []
                    bpm = None
                    for dch in child:
                        dtag = _local(dch.tag)
                        if dtag == "direction-type":
                            for dt in dch:
                                ttag = _local(dt.tag)
                                if ttag == "words":
                                    w = " ".join((dt.text or "").split()).strip()
                                    if w and len(w) <= 60:
                                        dir_words.append(w)
                                elif ttag == "rehearsal":
                                    r = " ".join((dt.text or "").split()).strip()
                                    if r:
                                        rehearsal_measures[m_num] = r[:24]
                                elif ttag == "dynamics":
                                    for dyn in dt:
                                        dname = _local(dyn.tag)
                                        if dname in _DYNAMICS_TAGS:
                                            all_dynamics.append((m_num, dname))
                                            ms["dynamics"].append(dname)
                                        elif dname == "other-dynamics" and (dyn.text or "").strip():
                                            od = (dyn.text or "").strip()[:20]
                                            all_dynamics.append((m_num, od))
                                            ms["dynamics"].append(od)
                                elif ttag == "wedge":
                                    wtype = dt.attrib.get("type", "").lower()
                                    if wtype in ("crescendo", "diminuendo"):
                                        short = "cresc." if wtype == "crescendo" else "dim."
                                        ms["dynamics"].append(short)
                                elif ttag == "pedal":
                                    ptype = dt.attrib.get("type", "start").lower()
                                    if ptype in ("start", "change", "continue", "sostenuto"):
                                        pedal_events += 1
                                        ms["pedal"] += 1
                                elif ttag == "metronome":
                                    unit = ""
                                    per_min = ""
                                    for mch in dt:
                                        mtag = _local(mch.tag)
                                        if mtag == "beat-unit" and (mch.text or "").strip():
                                            unit = mch.text.strip()
                                        elif mtag == "per-minute" and (mch.text or "").strip():
                                            per_min = mch.text.strip()
                                    if per_min:
                                        label = f"{unit}={per_min}" if unit else f"BPM={per_min}"
                                        dir_words.append(label)
                                        try:
                                            bpm = round(float(per_min.split("-")[0].strip()), 1)
                                        except ValueError:
                                            pass
                        elif dtag == "sound" and dch.attrib.get("tempo"):
                            try:
                                bpm = round(float(dch.attrib["tempo"]), 1)
                            except ValueError:
                                pass
                    if bpm is not None or any(
                        kw in " ".join(dir_words).lower()
                        for kw in ("allegro", "adagio", "andante", "largo", "lento", "presto", "moderato",
                                   "vivace", "grave", "tempo", "rit", "rall", "accel", "rubato", "piu mosso", "meno mosso")
                    ):
                        ttext = "; ".join(dir_words[:2])
                        entry = {"measure": m_num}
                        if ttext:
                            entry["text"] = ttext
                        if bpm is not None:
                            entry["bpm"] = bpm
                        if len(tempos) < 24 and (not tempos or tempos[-1] != entry):
                            tempos.append(entry)
                        ms["tempo"] = ttext or (f"BPM={bpm}" if bpm is not None else "")
                    for w in dir_words:
                        wl = w.lower()
                        if w not in ms["expressions"] and len(ms["expressions"]) < 6:
                            ms["expressions"].append(w)
                        if wl not in expression_terms and len(expression_terms) < 30:
                            expression_terms[wl] = {"term": w, "first_measure": m_num}
                elif ctag == "note":
                    is_rest = False
                    is_chord = False
                    is_grace = False
                    pitch_midi = None
                    dur_val = 0
                    voice = "1"
                    staff = "1"
                    for nch in child:
                        ntag = _local(nch.tag)
                        if ntag == "rest":
                            is_rest = True
                        elif ntag == "chord":
                            is_chord = True
                        elif ntag == "grace":
                            is_grace = True
                            ornaments["grace"] += 1
                            ms["ornaments"] += 1
                        elif ntag == "pitch":
                            step = ""
                            alter = 0.0
                            octave = 4
                            for pch in nch:
                                ptag = _local(pch.tag)
                                if ptag == "step" and (pch.text or "").strip().upper() in _STEP_TO_PC:
                                    step = pch.text.strip().upper()
                                elif ptag == "alter" and (pch.text or "").strip():
                                    try:
                                        alter = float(pch.text.strip())
                                    except ValueError:
                                        pass
                                elif ptag == "octave" and (pch.text or "").strip().lstrip("-").isdigit():
                                    octave = int(pch.text.strip())
                            if step:
                                pitch_midi = int(round((octave + 1) * 12 + _STEP_TO_PC[step] + alter))
                        elif ntag == "duration" and (nch.text or "").strip().isdigit():
                            dur_val = int(nch.text.strip())
                        elif ntag == "voice" and (nch.text or "").strip():
                            voice = nch.text.strip()
                        elif ntag == "staff" and (nch.text or "").strip():
                            staff = nch.text.strip()
                        elif ntag == "notations":
                            for nt in nch:
                                nttag = _local(nt.tag)
                                if nttag == "slur" and nt.attrib.get("type") == "start":
                                    slur_count += 1
                                elif nttag == "fermata":
                                    ms["fermata"] = True
                                    if m_num not in fermata_measures and len(fermata_measures) < 16:
                                        fermata_measures.append(m_num)
                                elif nttag == "arpeggiate":
                                    ornaments["arpeggiate"] += 1
                                    ms["ornaments"] += 1
                                elif nttag == "articulations":
                                    for art in nt:
                                        at = _local(art.tag)
                                        if at in _ARTICULATION_TAGS:
                                            articulations[at] += 1
                                elif nttag == "ornaments":
                                    for orn in nt:
                                        ot = _local(orn.tag)
                                        if ot in _ORNAMENT_TAGS:
                                            ornaments[ot] += 1
                                            ms["ornaments"] += 1
                    if is_rest or pitch_midi is None:
                        chord_size = 0
                        continue
                    total_notes += 1
                    ms["note_count"] += 1
                    ms["pitches"].append(pitch_midi)
                    all_pitches.append(pitch_midi)
                    q_dur = (dur_val / divisions) if (divisions and dur_val > 0) else (0.125 if is_grace else 0.5)
                    pitch_weights[pitch_midi % 12] += max(0.125, q_dur)
                    if is_grace or q_dur <= 0.25 + 1e-6:
                        ms["fast_notes"] += 1
                    stream_key = (staff, voice)
                    ms["voices"].add(stream_key)
                    if is_chord:
                        chord_size += 1
                        if chord_size > ms["chord_max"]:
                            ms["chord_max"] = chord_size
                    else:
                        chord_size = 1
                        if ms["chord_max"] < 1:
                            ms["chord_max"] = 1
                        prev = prev_pitch_by_stream.get(stream_key)
                        if prev is not None:
                            ms["leaps"].append(abs(pitch_midi - prev))
                        prev_pitch_by_stream[stream_key] = pitch_midi
                        in_chord_base_stream = stream_key
                    if is_chord and in_chord_base_stream is not None:
                        prev_pitch_by_stream[in_chord_base_stream] = max(prev_pitch_by_stream.get(in_chord_base_stream, pitch_midi), pitch_midi)
            if cur_key and not ms["key"]:
                ms["key"] = cur_key
            if cur_meter and not ms["meter"]:
                ms["meter"] = cur_meter
        part_staves[part_names.get(pid, pid)] = staves

    if total_notes == 0:
        raise ScoreAnalyzeError(tr("乐谱中没有可解析的音符."))

    measure_count = max(max_measure_idx, 1)
    if not keys:
        est = _estimate_key_from_pitches(pitch_weights)
        if est:
            keys.append({"measure": 1, "key": est, "estimated": True})

    sections = _build_xml_sections(measure_stats, measure_count, rehearsal_measures)
    dyn_levels = []
    seen_dyn = set()
    for _, d in all_dynamics:
        if d not in seen_dyn:
            seen_dyn.add(d)
            dyn_levels.append(d)

    return {
        "schema": 1,
        "mode": "score_analysis",
        "source_format": "musicxml",
        "title": title or tr("未命名乐谱"),
        "composer": composer,
        "parts": [{"name": k, "staves": v} for k, v in part_staves.items()],
        "summary": {
            "measure_count": measure_count,
            "total_notes": total_notes,
            "pitch_range": {
                "low": _midi_name(min(all_pitches)),
                "high": _midi_name(max(all_pitches)),
                "low_midi": min(all_pitches),
                "high_midi": max(all_pitches),
            },
            "keys": keys[:12],
            "time_signatures": time_sigs[:10],
            "tempos": tempos[:16],
            "dynamics_used": dyn_levels[:16],
            "expression_terms": list(expression_terms.values())[:20],
            "pedal_events": pedal_events,
            "slur_count": slur_count,
            "articulations": dict(articulations.most_common(10)),
            "ornaments": dict(ornaments.most_common(10)),
            "fermata_measures": fermata_measures,
        },
        "sections": sections,
    }


def _build_xml_sections(measure_stats: dict, measure_count: int, rehearsal_measures: dict) -> list:
    target_sections = min(10, max(1, (measure_count + 7) // 8))
    chunk = max(4, math.ceil(measure_count / target_sections))
    boundaries = [1]
    for m in sorted(rehearsal_measures):
        if 1 < m <= measure_count and m - boundaries[-1] >= 4:
            boundaries.append(m)
    if len(boundaries) <= 2:
        boundaries = list(range(1, measure_count + 1, chunk))
    elif len(boundaries) > 10:
        step = math.ceil(len(boundaries) / 10)
        boundaries = boundaries[::step]
        if boundaries[0] != 1:
            boundaries.insert(0, 1)

    sections = []
    for idx, start in enumerate(boundaries):
        end = (boundaries[idx + 1] - 1) if idx + 1 < len(boundaries) else measure_count
        if end < start:
            continue
        pitches = []
        notes = fast = pedal = orn = chord_max = max_leap = 0
        voices_max = 0
        dyns, exprs, tempos = [], [], []
        fermatas = []
        sec_key = sec_meter = ""
        for m in range(start, end + 1):
            st = measure_stats.get(m)
            if not st:
                continue
            if st["key"] and not sec_key:
                sec_key = st["key"]
            if st["meter"] and not sec_meter:
                sec_meter = st["meter"]
            if st["tempo"] and st["tempo"] not in tempos:
                tempos.append(st["tempo"])
            pitches.extend(st["pitches"])
            notes += st["note_count"]
            fast += st["fast_notes"]
            pedal += st["pedal"]
            orn += st["ornaments"]
            chord_max = max(chord_max, st["chord_max"])
            if st["leaps"]:
                max_leap = max(max_leap, max(st["leaps"]))
            voices_max = max(voices_max, len(st["voices"]))
            for d in st["dynamics"]:
                if d not in dyns and len(dyns) < 8:
                    dyns.append(d)
            for e in st["expressions"]:
                if e not in exprs and len(exprs) < 6:
                    exprs.append(e)
            if st["fermata"]:
                fermatas.append(m)
        span_len = end - start + 1
        npm = round(notes / span_len, 1)
        fast_pct = round(fast * 100 / notes) if notes else 0
        highlights = []
        if fast_pct >= 35 or npm >= 18:
            highlights.append("高密度跑动")
        if chord_max >= 4:
            highlights.append("厚重和弦")
        if max_leap >= 12:
            highlights.append("大跨度跳进")
        if voices_max >= 3:
            highlights.append("多声部织体")
        if pedal >= max(2, span_len // 3):
            highlights.append("踏板频繁")
        if orn >= 2:
            highlights.append("装饰音/琶音")
        if any(d in ("ff", "fff", "sfz", "sffz") for d in dyns) and any(d in ("pp", "ppp", "p") for d in dyns):
            highlights.append("强弱对比剧烈")
        elif any(d in ("ff", "fff", "f", "sfz") for d in dyns):
            highlights.append("强奏段落")
        elif any(d in ("pp", "ppp", "p") for d in dyns) and not any(d in ("f", "ff", "fff") for d in dyns):
            highlights.append("轻柔段落")

        entry = {
            "measures": f"{start}-{end}" if start != end else str(start),
            "key": sec_key,
            "meter": sec_meter,
            "notes_per_measure": npm,
            "max_chord_size": chord_max,
            "max_leap_semitones": max_leap,
            "fast_note_ratio_percent": fast_pct,
        }
        if start in rehearsal_measures:
            entry["rehearsal"] = rehearsal_measures[start]
        if pitches:
            entry["pitch_range"] = f"{_midi_name(min(pitches))}-{_midi_name(max(pitches))}"
            entry["mean_pitch"] = _midi_name(round(sum(pitches) / len(pitches)))
        if tempos:
            entry["tempos"] = tempos[:3]
        if dyns:
            entry["dynamics"] = dyns
        if exprs:
            entry["expressions"] = exprs
        if fermatas:
            entry["fermatas"] = fermatas[:4]
        if highlights:
            entry["highlights"] = highlights
        sections.append(entry)
    return sections


def _read_vlq_tolerant(data: bytes, pos: int, end: int):
    val = 0
    for _ in range(4):
        if pos >= end:
            raise ScoreAnalyzeError(tr("MIDI 文件数据不完整."))
        b = data[pos]
        pos += 1
        val = (val << 7) | (b & 0x7f)
        if b < 0x80:
            return val, pos
    raise ScoreAnalyzeError(tr("MIDI 文件变长整数无效."))


def _parse_midi_tolerant(data: bytes):
    """兼容真实世界常见 SMF 0/1 MIDI（容忍尾部填充与未闭合末音）。"""
    if len(data) < 14 or len(data) > MAX_SCORE_BYTES or data[:4] != b"MThd":
        raise ScoreAnalyzeError(tr("无效的 MIDI 文件."))
    hdr_len = int.from_bytes(data[4:8], "big")
    fmt, count, division = struct.unpack(">HHH", data[8:14])
    if hdr_len < 6 or fmt not in (0, 1) or count < 1 or division == 0 or (division & 0x8000):
        raise ScoreAnalyzeError(tr("不支持此 MIDI 格式（仅支持 SMF 0/1 与 PPQ 时基）."))
    pos = 8 + hdr_len
    tracks = []
    total_events = 0
    for _ in range(count):
        if pos + 8 > len(data) or data[pos:pos + 4] != b"MTrk":
            break
        size = int.from_bytes(data[pos + 4:pos + 8], "big")
        start = pos + 8
        end = min(len(data), start + size)
        pos = start + size
        cur = start
        tick = 0
        running = None
        events = []
        while cur < end:
            try:
                delta, cur = _read_vlq_tolerant(data, cur, end)
            except ScoreAnalyzeError:
                break
            tick += delta
            if cur >= end:
                break
            status = data[cur]
            if status >= 0x80:
                cur += 1
            elif running is not None:
                status = running
            else:
                break
            if 0x80 <= status < 0xf0:
                running = status
                plen = 1 if (status & 0xf0) in (0xc0, 0xd0) else 2
                if cur + plen > end:
                    break
                payload = data[cur:cur + plen]
                cur += plen
                events.append((tick, bytes([status]) + payload))
            elif status == 0xff:
                running = None
                if cur >= end:
                    break
                mtype = data[cur]
                cur += 1
                try:
                    mlen, cur = _read_vlq_tolerant(data, cur, end)
                except ScoreAnalyzeError:
                    break
                if cur + mlen > end:
                    break
                payload = data[cur:cur + mlen]
                cur += mlen
                events.append((tick, bytes([0xff, mtype]) + payload))
                if mtype == 0x2f:
                    break
            elif status in (0xf0, 0xf7):
                running = None
                try:
                    slen, cur = _read_vlq_tolerant(data, cur, end)
                except ScoreAnalyzeError:
                    break
                cur = min(end, cur + slen)
            else:
                break
            total_events += 1
            if total_events > MAX_MIDI_EVENTS:
                raise ScoreAnalyzeError(tr("MIDI 事件过多，超出解析上限."))
        tracks.append(events)
    if not tracks:
        raise ScoreAnalyzeError(tr("MIDI 中没有有效音轨."))
    return fmt, division, tracks


def analyze_midi_bytes(midi_bytes: bytes, *, filename: str = "", title_hint: str = "") -> dict:
    """用标准库直接解析 MIDI，提取速度起伏、力度层次、踏板、音区/和弦/跳进与分段结构。"""
    fmt, ppq, tracks = _parse_midi_tolerant(midi_bytes)
    title = title_hint.strip()
    if not title and filename:
        title = Path(filename).stem.replace("_", " ").strip()[:160]

    tempos = {0: 500000}
    time_sigs = {0: (4, 4)}
    key_events = []
    track_names = []
    text_markers = []
    pedal_events = []       # (tick, cc, val)
    max_tick = 0

    for t_idx, events in enumerate(tracks):
        tname = ""
        for tick, msg in events:
            if tick > max_tick:
                max_tick = tick
            if len(msg) >= 2 and msg[0] == 0xff:
                mtype = msg[1]
                payload = msg[2:]
                if mtype == 0x51 and len(payload) == 3:
                    us = int.from_bytes(payload, "big")
                    if us > 0:
                        tempos[tick] = us
                elif mtype == 0x58 and len(payload) >= 2:
                    num = max(1, payload[0])
                    den = 1 << min(6, payload[1])
                    time_sigs[tick] = (num, den)
                elif mtype == 0x59 and len(payload) >= 2:
                    sf = struct.unpack("b", payload[:1])[0]
                    mi = payload[1]
                    key_events.append((tick, _key_label(sf, "minor" if mi == 1 else "major")))
                elif mtype == 0x03 and payload and not tname:
                    tname = payload.decode("utf-8", "replace").strip()[:60]
                elif mtype in (0x01, 0x06) and payload and len(text_markers) < 16:
                    txt = " ".join(payload.decode("utf-8", "replace").split()).strip()[:60]
                    if txt:
                        text_markers.append((tick, txt))
            elif len(msg) == 3 and (msg[0] & 0xf0) == 0xb0:
                cc, val = msg[1], msg[2]
                if cc in (64, 66, 67):
                    pedal_events.append((tick, cc, val))
        if tname:
            track_names.append(tname)

    # Build tempo map
    t_ticks, t_secs, t_rates = [], [], []
    sec_acc, prev_t, rate = 0.0, 0, 0.5 / ppq
    sorted_tempos = sorted(tempos.items())
    for tk, us in sorted_tempos:
        sec_acc += (tk - prev_t) * rate
        t_ticks.append(tk)
        t_secs.append(sec_acc)
        rate = us / 1_000_000.0 / ppq
        prev_t = tk
        t_rates.append(rate)

    def tick_to_sec(tk: int) -> float:
        idx = max(0, bisect_right(t_ticks, tk) - 1)
        return t_secs[idx] + (tk - t_ticks[idx]) * t_rates[idx]

    # Build measure grid from time signatures
    sorted_ts = sorted(time_sigs.items())
    measure_starts = [0]
    m_cur_tick = 0
    ts_idx = 0
    while m_cur_tick < max_tick:
        while ts_idx + 1 < len(sorted_ts) and sorted_ts[ts_idx + 1][0] <= m_cur_tick:
            ts_idx += 1
        num, den = sorted_ts[ts_idx][1]
        m_len = max(1, round(ppq * 4 * num / den))
        nxt = m_cur_tick + m_len
        if ts_idx + 1 < len(sorted_ts) and m_cur_tick < sorted_ts[ts_idx + 1][0] < nxt:
            nxt = sorted_ts[ts_idx + 1][0]
        m_cur_tick = nxt
        measure_starts.append(m_cur_tick)
        if len(measure_starts) > 4000:
            break

    def tick_to_measure(tk: int) -> int:
        return max(1, bisect_right(measure_starts, tk))

    # Extract notes
    notes = []  # (on_tick, on_sec, dur_sec, pitch, vel, track_idx)
    tracks_with_notes = set()
    for t_idx, events in enumerate(tracks):
        active = defaultdict(deque)
        for tick, msg in events:
            if len(msg) < 3:
                continue
            status = msg[0]
            kind = status & 0xf0
            ch = status & 0x0f
            if kind not in (0x80, 0x90) or ch == 9:
                continue
            pitch, vel = msg[1], msg[2]
            key = (ch, pitch)
            if kind == 0x90 and vel > 0:
                active[key].append((tick, vel))
            elif active[key]:
                on_tk, on_vel = active[key].popleft()
                on_s = tick_to_sec(on_tk)
                off_s = max(on_s + 0.01, tick_to_sec(tick))
                notes.append((on_tk, on_s, off_s - on_s, pitch, on_vel, t_idx))
                tracks_with_notes.add(t_idx)
        for (_, pitch), q in active.items():
            while q:
                on_tk, on_vel = q.popleft()
                on_s = tick_to_sec(on_tk)
                off_s = max(on_s + 0.05, tick_to_sec(max_tick))
                notes.append((on_tk, on_s, off_s - on_s, pitch, on_vel, t_idx))
                tracks_with_notes.add(t_idx)

    if not notes:
        raise ScoreAnalyzeError(tr("MIDI 中没有可解析的音符."))

    notes.sort(key=lambda x: (x[0], x[3]))
    duration_sec = max(tick_to_sec(max_tick), max(n[1] + n[2] for n in notes))
    measure_count = max(tick_to_measure(notes[-1][0]), 1)

    pitches = [n[3] for n in notes]
    vels = [n[4] for n in notes]
    vel_mean = sum(vels) / len(vels)
    vel_std = math.sqrt(sum((v - vel_mean) ** 2 for v in vels) / len(vels))

    pitch_weights = defaultdict(float)
    for n in notes:
        pitch_weights[n[3] % 12] += min(4.0, max(0.05, n[2]))

    keys = []
    for tk, klab in key_events:
        m = tick_to_measure(tk)
        if not keys or keys[-1]["key"] != klab:
            keys.append({"measure": m, "key": klab})
    if not keys:
        est = _estimate_key_from_pitches(pitch_weights)
        if est:
            keys.append({"measure": 1, "key": est, "estimated": True})

    ts_list = []
    for tk, (num, den) in sorted_ts:
        mlab = f"{num}/{den}"
        if not ts_list or ts_list[-1]["meter"] != mlab:
            ts_list.append({"measure": tick_to_measure(tk), "meter": mlab})

    # Tempo summary & notable changes
    bpms = [round(60_000_000.0 / us, 1) for _, us in sorted_tempos]
    tempo_changes = []
    last_bpm = None
    for tk, us in sorted_tempos:
        b = round(60_000_000.0 / us, 1)
        if last_bpm is None or abs(b - last_bpm) >= max(4.0, last_bpm * 0.06):
            tempo_changes.append({"measure": tick_to_measure(tk), "time": _fmt_time(tick_to_sec(tk)), "bpm": b})
            last_bpm = b
            if len(tempo_changes) >= 12:
                break

    # Sustain pedal intervals (CC64 >= 64)
    pedal_events.sort(key=lambda x: x[0])
    sustain_intervals = []
    sus_start = None
    cc64_press = cc66_press = cc67_press = 0
    for tk, cc, val in pedal_events:
        s = tick_to_sec(tk)
        if cc == 64:
            if val >= 64 and sus_start is None:
                sus_start = s
                cc64_press += 1
            elif val < 64 and sus_start is not None:
                if s > sus_start:
                    sustain_intervals.append((sus_start, s))
                sus_start = None
        elif cc == 66 and val >= 64:
            cc66_press += 1
        elif cc == 67 and val >= 64:
            cc67_press += 1
    if sus_start is not None and duration_sec > sus_start:
        sustain_intervals.append((sus_start, duration_sec))
    total_sustain = sum(b - a for a, b in sustain_intervals)
    sustain_ratio = round(min(100.0, total_sustain * 100.0 / max(duration_sec, 0.1)))

    # Section slicing by measures
    target_sections = min(10, max(1, (measure_count + 7) // 8))
    chunk = max(4, math.ceil(measure_count / target_sections))
    sections = []
    climax_sec = None
    climax_score = -1.0

    for start_m in range(1, measure_count + 1, chunk):
        end_m = min(measure_count, start_m + chunk - 1)
        s_tick = measure_starts[start_m - 1]
        e_tick = measure_starts[end_m] if end_m < len(measure_starts) else max_tick + 1
        s_time = tick_to_sec(s_tick)
        e_time = tick_to_sec(e_tick) if end_m < len(measure_starts) else duration_sec
        sec_notes = [n for n in notes if s_tick <= n[0] < e_tick]
        if not sec_notes:
            continue
        spitches = [n[3] for n in sec_notes]
        svels = [n[4] for n in sec_notes]
        span_sec = max(0.5, e_time - s_time)
        nps = round(len(sec_notes) / span_sec, 1)

        # Simultaneous chord size (onsets within 40ms)
        chord_max = 1
        cur_chord = 1
        prev_on = sec_notes[0][1]
        for n in sec_notes[1:]:
            if n[1] - prev_on <= 0.04:
                cur_chord += 1
                if cur_chord > chord_max:
                    chord_max = cur_chord
            else:
                cur_chord = 1
                prev_on = n[1]

        # Max melodic leap within same track
        max_leap = 0
        last_by_track = {}
        for n in sec_notes:
            prev_p = last_by_track.get(n[5])
            if prev_p is not None and n[1] - prev_p[0] > 0.04:
                max_leap = max(max_leap, abs(n[3] - prev_p[1]))
            last_by_track[n[5]] = (n[1], n[3])

        # Section tempo stats
        sec_bpms = []
        idx0 = max(0, bisect_right(t_ticks, s_tick) - 1)
        sec_bpms.append(round(60_000_000.0 / sorted_tempos[idx0][1], 1))
        for tk, us in sorted_tempos:
            if s_tick < tk < e_tick:
                sec_bpms.append(round(60_000_000.0 / us, 1))
        avg_bpm = round(sum(sec_bpms) / len(sec_bpms), 1)
        bpm_span = max(sec_bpms) - min(sec_bpms)

        # Section sustain overlap
        sec_sus = 0.0
        for a, b in sustain_intervals:
            ov = min(b, e_time) - max(a, s_time)
            if ov > 0:
                sec_sus += ov
        sec_sus_pct = round(min(100.0, sec_sus * 100.0 / span_sec))

        v_avg = round(sum(svels) / len(svels))
        energy = v_avg * 0.7 + min(20.0, nps) * 2.5 + chord_max * 4.0
        if energy > climax_score:
            climax_score = energy
            climax_sec = {"measures": f"{start_m}-{end_m}", "time": f"{_fmt_time(s_time)}-{_fmt_time(e_time)}", "velocity_mean": v_avg}

        highlights = []
        if v_avg >= max(88, vel_mean + vel_std * 0.7):
            highlights.append("强奏/高潮段")
        elif v_avg <= min(58, vel_mean - vel_std * 0.7):
            highlights.append("轻柔抒情段")
        if bpm_span >= 6.0:
            highlights.append("速度起伏/弹性节奏")
        if nps >= 10.0:
            highlights.append("高密度快速跑动")
        if chord_max >= 4:
            highlights.append("厚重和弦")
        if max_leap >= 12:
            highlights.append("大跨度跳进")
        if sec_sus_pct >= 55:
            highlights.append("强踏板共鸣")

        sec_entry = {
            "measures": f"{start_m}-{end_m}" if start_m != end_m else str(start_m),
            "time": f"{_fmt_time(s_time)}-{_fmt_time(e_time)}",
            "avg_bpm": avg_bpm,
            "velocity_mean": v_avg,
            "velocity_range": f"{min(svels)}-{max(svels)}",
            "pitch_range": f"{_midi_name(min(spitches))}-{_midi_name(max(spitches))}",
            "notes_per_sec": nps,
            "max_chord_size": chord_max,
            "max_leap_semitones": max_leap,
        }
        if bpm_span >= 4.0:
            sec_entry["bpm_range"] = f"{min(sec_bpms)}-{max(sec_bpms)}"
        if sec_sus_pct > 0:
            sec_entry["sustain_ratio_percent"] = sec_sus_pct
        if highlights:
            sec_entry["highlights"] = highlights
        sections.append(sec_entry)

    return {
        "schema": 1,
        "mode": "score_analysis",
        "source_format": "midi",
        "title": title or tr("未命名 MIDI"),
        "track_names": track_names[:8],
        "summary": {
            "format": fmt,
            "tracks_with_notes": len(tracks_with_notes),
            "duration_sec": round(duration_sec, 1),
            "duration_text": _fmt_time(duration_sec),
            "measure_count": measure_count,
            "total_notes": len(notes),
            "pitch_range": {
                "low": _midi_name(min(pitches)),
                "high": _midi_name(max(pitches)),
                "low_midi": min(pitches),
                "high_midi": max(pitches),
            },
            "keys": keys[:10],
            "time_signatures": ts_list[:10],
            "tempo_profile": {
                "initial_bpm": bpms[0],
                "min_bpm": min(bpms),
                "max_bpm": max(bpms),
                "changes": tempo_changes,
            },
            "dynamics_profile": {
                "velocity_min": min(vels),
                "velocity_max": max(vels),
                "velocity_mean": round(vel_mean, 1),
                "velocity_std": round(vel_std, 1),
                "climax": climax_sec,
            },
            "pedal_usage": {
                "sustain_presses": cc64_press,
                "sustain_ratio_percent": sustain_ratio,
                "sostenuto_presses": cc66_press,
                "una_corda_presses": cc67_press,
            },
            "text_markers": [{"measure": tick_to_measure(tk), "text": txt} for tk, txt in text_markers[:10]],
        },
        "sections": sections,
    }


def analyze_file(path, *, converter=None, temp_dir=None) -> dict:
    """分析任意受支持的乐谱或 MIDI 文件；MusicXML/MIDI 无需外部工具，其余按需转成 MXL。"""
    src = Path(path).resolve()
    if not src.is_file():
        raise ScoreAnalyzeError(tr("请选择有效的乐谱或 MIDI 文件."))
    suffix = src.suffix.lower()
    if suffix in (".mxl", ".musicxml", ".xml"):
        return analyze_musicxml_bytes(_read_mxl_xml(src), filename=src.name)
    if suffix in (".mid", ".midi"):
        if src.stat().st_size > MAX_SCORE_BYTES:
            raise ScoreAnalyzeError(tr("MIDI 文件过大，无法解析."))
        return analyze_midi_bytes(src.read_bytes(), filename=src.name)
    if suffix in (".mscz", ".mscx", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"):
        if converter is None:
            raise ScoreAnalyzeError(tr("解析此格式需要先安装对应音乐转换组件."))
        import tempstore
        import shutil
        own_tmp = ""
        try:
            work = temp_dir or tempstore.mkdtemp("misc", prefix="score-analyze-")
            if not temp_dir:
                own_tmp = work
            out = Path(work) / "score.mxl"
            converter(str(src), str(out))
            return analyze_musicxml_bytes(_read_mxl_xml(out), filename=src.name)
        finally:
            if own_tmp:
                shutil.rmtree(own_tmp, ignore_errors=True)
    raise ScoreAnalyzeError(tr("不支持的原曲解析文件格式."))


def build_score_analysis_prompt(data: dict) -> str:
    """拼装交给聊天对象的「原曲解析」隐藏提示词。"""
    return (
        "用户通过「乐曲分析 → 原曲解析」上传了这份原乐谱/MIDI 的结构化解析数据（无演奏对比）。"
        "请以你平常的语气与人设，结合其中的调性、拍号、速度变化、力度/表情记号、踏板、织体密度、音域与各小节/乐段技术特征，"
        "自然地为用户解析这首曲子的【演奏技巧要点】与【具体情感表达】（可具体到对应小节或乐段，说明触键、分句、呼吸、踏板与张力层次）。"
        "严格以解析数据中实际存在的记号与特征为依据：若来源为纯 MIDI 或缺少谱面文字表情/指法记号，就如实依据速度起伏、力度层次、踏板与织体展开分析，"
        "不要凭空编造谱面上没有给出的记号或小节细节。\n"
        "原曲结构化解析：\n"
        + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    )
