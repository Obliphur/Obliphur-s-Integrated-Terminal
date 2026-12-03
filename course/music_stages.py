# -*- coding: utf-8 -*-
"""音乐素养 Stages 1–4 课程包与 Stage 0–4 统一调度（乐理与练耳 + 演奏与视奏）。"""

from __future__ import annotations

import copy
import random

from .music_stage0 import (
    STAGE0_EXAM,
    STAGE0_UNITS,
    _make_chord_drill,
    _make_ear_melody,
    _make_ear_rhythm,
    _make_note_drill,
    _make_staff_drill,
    _seq,
    _weak_to_drill,
    generate_performance_session as _gen_perf_s0,
    generate_stage0_exam,
    generate_theory_session as _gen_theory_s0,
)

MUSIC_STAGES = [
    {"stage": 0, "title": "Stage 0 · 启蒙坐标", "summary": "琴键坐标、高低音锚点、基础节拍与极简双手配合。"},
    {"stage": 1, "title": "Stage 1 · 双手与调性入门", "summary": "C/G/F/D 大调与关系小调、分解/柱式伴奏、I–IV–V–I 进行。"},
    {"stage": 2, "title": "Stage 2 · 节奏拓展与和声意识", "summary": "附点/切分/三连音、多升降号调性、三和弦转位与终止式听辨。"},
    {"stage": 3, "title": "Stage 3 · 复调、属七与乐句呼吸", "summary": "二声部复调独立控制、属七和弦色彩、踏板与二/三段体曲式。"},
    {"stage": 4, "title": "Stage 4 · 进阶素养与风格演绎", "summary": "复合和声与转调听辨、即兴配伴奏骨架、巴洛克/古典/浪漫三风格打磨。"},
]

_STAGE1_4_UNITS = [
    # Stage 1
    {"stage": 1, "id": "1.1", "title": "C/G 大调音阶与左手分解伴奏", "summary": "G 大调（1 个升号 F#）识谱与按奏、左手阿尔贝蒂分解伴奏托底、纯四/纯五/大小三度听辨。", "target_bpm": 70, "skills": ["g_major", "alberti_bass", "interval_ear_1"]},
    {"stage": 1, "id": "1.2", "title": "F/D 大调与关系小调", "summary": "F 大调（Bb）与 D 大调（F#/C#）、a 和声小调、大/小三和弦色彩辨识与 MIDI 按奏。", "target_bpm": 72, "skills": ["f_d_major", "minor_triads", "chord_color_1"]},
    {"stage": 1, "id": "1.3", "title": "柱式/半分解伴奏与 I–IV–V–I 进行", "summary": "正三和弦 I–IV–V–I 骨架连接、终止式初步听辨与 8 小节小步舞曲风格乐段。", "target_bpm": 74, "skills": ["primary_triads", "chord_progression_1", "minuet_phrasing"]},
    {"stage": 1, "id": "1.4", "title": "Stage 1 综合视奏与乐句收放", "summary": "8 小节双手不断拍视奏与 Stage 1 代表作打磨，冲刺 Stage 1 结业考核。", "target_bpm": 76, "skills": ["s1_sight_reading", "s1_repertoire"]},
    # Stage 2
    {"stage": 2, "id": "2.1", "title": "附点、切分与三连音节奏", "summary": "附点四分音符与切分节奏模打、三连音均匀分配、强律动双手练习曲。", "target_bpm": 76, "skills": ["dotted_syncopation", "triplets", "rhythmic_etude"]},
    {"stage": 2, "id": "2.2", "title": "多升降号调性（A / Bb / Eb 大调）", "summary": "2–3 个升降号调性的快速读谱、临时升降号视奏与对应调性三和弦按奏。", "target_bpm": 78, "skills": ["multi_accidentals", "a_bb_eb_major", "accidental_sight"]},
    {"stage": 2, "id": "2.3", "title": "三和弦转位与终止式听辨", "summary": "三和弦第一/第二转位（6 / 64 和弦）指法按奏，正格/半/变格终止式听辨。", "target_bpm": 80, "skills": ["triad_inversions", "cadence_ear", "voice_leading"]},
    {"stage": 2, "id": "2.4", "title": "左右手独立性与强弱对比", "summary": "左手独立线条伴奏、双手强弱层次对比与 Stage 2 综合代表乐段。", "target_bpm": 82, "skills": ["hand_independence", "dynamics_contrast", "s2_repertoire"]},
    # Stage 3
    {"stage": 3, "id": "3.1", "title": "二声部复调独立控制", "summary": "巴赫风格二声部模仿织体，双手各自独立呼吸与声部清晰度控制。", "target_bpm": 82, "skills": ["two_voice_polyphony", "imitation_sight"]},
    {"stage": 3, "id": "3.2", "title": "属七和弦（V7）与和弦色彩听辨", "summary": "四音属七和弦（G7/C7/D7）按奏、大小增减与属七四种和弦色彩盲听。", "target_bpm": 84, "skills": ["dominant_seventh", "seventh_chord_ear"]},
    {"stage": 3, "id": "3.3", "title": "延音踏板概念与歌唱性乐句", "summary": "宽音域琶音伴奏配右手歌唱性长线条、12 小节双手视奏与音色平衡。", "target_bpm": 86, "skills": ["pedal_phrasing", "cantabile_balance"]},
    {"stage": 3, "id": "3.4", "title": "曲式分析（二段体/三段体）与 Stage 3 综合打磨", "summary": "二段体/三段体（ABA）结构辨识与 Stage 3 完整代表乐段打磨。", "target_bpm": 88, "skills": ["musical_form", "s3_repertoire"]},
    # Stage 4
    {"stage": 4, "id": "4.1", "title": "复合和声、二级/副属和弦与转调听辨", "summary": "ii7–V7–I 爵士/古典进行、向上方属调或关系小调转调的听觉辨识。", "target_bpm": 88, "skills": ["secondary_dominant", "modulation_ear"]},
    {"stage": 4, "id": "4.2", "title": "即兴配伴奏骨架与五音旋律听弹", "summary": "I–vi–ii–V7–I 和声骨架即时配弹，以及 5 音调性旋律快速听弹。", "target_bpm": 90, "skills": ["harmonization", "five_note_ear"]},
    {"stage": 4, "id": "4.3", "title": "巴洛克、古典、浪漫三风格对比打磨", "summary": "按断连触键、工整织体与浪漫弹性呼吸区分三大时期风格处理。", "target_bpm": 92, "skills": ["style_baroque_classical_romantic", "articulation_mastery"]},
    {"stage": 4, "id": "4.4", "title": "中高级综合视奏与 Stage 4 终极结业打磨", "summary": "多升降号双手视奏与全阶段终极代表作，冲刺 Stage 4 结业考核。", "target_bpm": 96, "skills": ["s4_sight_reading", "s4_repertoire"]},
]

ALL_UNITS = [dict(u, stage=0) for u in STAGE0_UNITS] + _STAGE1_4_UNITS
ALL_UNIT_ORDER = tuple(u["id"] for u in ALL_UNITS)

STAGE_EXAMS = {
    0: dict(STAGE0_EXAM, stage=0),
    1: {"stage": 1, "id": "1.exam", "title": "Stage 1 结业大考", "summary": "G/F/D 调性识谱与三和弦按奏 + 大小三和弦/音程听辨 + 分解伴奏与 Stage 1 双手视奏。", "target_bpm": 76, "skills": ["stage1_mastery"]},
    2: {"stage": 2, "id": "2.exam", "title": "Stage 2 结业大考", "summary": "多升降号识谱与转位和弦 + 切分节奏与终止式听辨 + 独立声部双手视奏与代表乐段。", "target_bpm": 82, "skills": ["stage2_mastery"]},
    3: {"stage": 3, "id": "3.exam", "title": "Stage 3 结业大考", "summary": "二声部复调、属七和弦按奏与色彩听辨 + 曲式判断 + 歌唱性双手视奏与代表乐段。", "target_bpm": 88, "skills": ["stage3_mastery"]},
    4: {"stage": 4, "id": "4.exam", "title": "Stage 4 终极结业大考", "summary": "复合和声、转调听辨与 5 音旋律听弹 + 多风格中高级双手视奏与终极代表作。", "target_bpm": 94, "skills": ["stage4_mastery"]},
}


def get_stage_for_unit(unit_id: str) -> int:
    uid = str(unit_id or "0.1")
    if uid.endswith(".exam"):
        try:
            return max(0, min(4, int(uid.split(".")[0])))
        except Exception:
            return 0
    for u in ALL_UNITS:
        if u["id"] == uid:
            return int(u["stage"])
    return 0


def get_unit_meta(unit_id: str) -> dict:
    uid = str(unit_id or "0.1")
    if uid.endswith(".exam"):
        return STAGE_EXAMS.get(get_stage_for_unit(uid), STAGE_EXAMS[0])
    for u in ALL_UNITS:
        if u["id"] == uid:
            return u
    return ALL_UNITS[0]


def _make_ear_choice(idx: int, prompt: str, hint: str, play_seq: list, answer: str, choices: list[dict]) -> dict:
    return {
        "id": f"d_ec_{idx}_{answer}",
        "kind": "ear_choice",
        "prompt": prompt,
        "hint": hint,
        "target": {"play": list(play_seq), "answer": answer, "choices": choices},
        "is_core_staff": False,
    }


_STAGE1_4_CONCEPTS = {
    "1.1": [
        {"title": "G 大调（1 个升号 F#）与五度圈起点", "body": "G 大调以 G 为主音，第 7 音需要升高 F 为 F#，才能保证导音到主音的半音张力。"},
        {"title": "阿尔贝蒂分解伴奏", "body": "把柱式和弦拆成「低-高-中-高」流动音型（如 C3-G3-E3-G3），左手腕部放松像画小弧线一样带动。"},
    ],
    "1.2": [
        {"title": "F 大调（Bb）与 D 大调（F#, C#）", "body": "F 大调第 4 音降为 Bb；D 大调升高 F# 与 C#。弹奏前先在心里点亮对应黑键位置。"},
        {"title": "大三和弦 vs 小三和弦", "body": "大三和弦结构为「大三度+小三度」，明亮开阔；小三和弦为「小三度+大三度」，柔和略带忧郁。"},
    ],
    "1.3": [
        {"title": "正三和弦骨架 I–IV–V–I", "body": "C 大调的 I(C-E-G)、IV(F-A-C)、V(G-B-D) 覆盖了绝大多数基础伴奏进行，注意共同音保持不动以减少手部跳跃。"},
        {"title": "小步舞曲式的乐句呼吸", "body": "每 4 小节构成一个清晰分句，第 4 小节通常在 V 上半终止或 I 上收束，抬手呼吸感要自然。"},
    ],
    "1.4": [
        {"title": "Stage 1 双手视奏要点", "body": "先扫调号与拍号，再看左手伴奏型是否规律（如柱式或分解），把注意力留给右手旋律线。"},
        {"title": "乐句强弱收放", "body": "上行时自然微渐强，句尾长音适当收轻，避免机械敲击每一个音。"},
    ],
    "2.1": [
        {"title": "附点与切分律动", "body": "附点四分音符占 1.5 拍，常接一个八分音符补足 2 拍；切分音把重音移到弱拍或半拍上，心里必须稳住均匀的底层脉冲。"},
        {"title": "三连音（Triplet）", "body": "一拍内均分三个音，不要弹成「长-短-短」，默念「1-2-3」保持等距。"},
    ],
    "2.2": [
        {"title": "多升降号调性定位", "body": "A 大调（3#：F#, C#, G#）、Bb 大调（2b：Bb, Eb）、Eb 大调（3b：Bb, Eb, Ab）。记清升降号出现顺序：升号 F-C-G-D，降号 B-E-A-D。"},
        {"title": "临时升降号", "body": "临时升降号只对当前小节内同音高有效，跨小节线自动还原。"},
    ],
    "2.3": [
        {"title": "三和弦第一与第二转位", "body": "把根音翻高八度成为第一转位（6 和弦，如 E-G-C）；再把三音翻高八度成为第二转位（64 和弦，如 G-C-E），使声部连接更平顺。"},
        {"title": "三种常见终止式", "body": "正格终止（V→I）完满收束；半终止（→V）悬而未决；变格终止（IV→I）温厚庄重。"},
    ],
    "2.4": [
        {"title": "左右手声部独立", "body": "左手不再只是单调打拍，而是拥有自己的对话线条。练习时先单手各自唱着弹熟，再合手。"},
        {"title": "强弱对比（p / mf / f）", "body": "右手旋律保持歌唱性突出，左手伴奏压低一层音量作为背景托底。"},
    ],
    "3.1": [
        {"title": "二声部复调织体", "body": "复调音乐里没有纯粹的伴奏，左右手都是平等的主角。主题在另一只手出现时，需要清晰交接。"},
        {"title": "独立分句与呼吸", "body": "一个声部正在连奏延续时，另一声部可能需要干脆抬手进入新乐句，切忌双手一起糊掉。"},
    ],
    "3.2": [
        {"title": "属七和弦（V7）的解决张力", "body": "在属三和弦上方叠加一个小七度（如 G-B-D-F），三音（导音）倾向往上回主音，七音倾向往下落到主和弦三音。"},
        {"title": "四种基础和弦色彩", "body": "大三明亮、小三柔和、减三紧张收缩、属七带着强烈的向前解决欲望。"},
    ],
    "3.3": [
        {"title": "音后踏板（Syncopated Pedal）", "body": "不是和手一起踩，而是「手先落键 → 脚随即踩下 → 换和弦落键瞬间脚迅速抬起再踩」，保证和声干净不混浊。"},
        {"title": "歌唱性长线条", "body": "宽音域左手琶音要贴键滚过，把支撑重心留给右手高音区长旋律。"},
    ],
    "3.4": [
        {"title": "二段体（AB）与三段体（ABA）", "body": "二段体呈示两个对比段落；三段体在中间展开对比段落 B 后，完整或变化再现 A 段，带来结构圆满感。"},
        {"title": "Stage 3 综合演绎", "body": "兼顾声部主次、和声色彩变化与段落呼吸，把整首小品当成完整作品对待。"},
    ],
    "4.1": [
        {"title": "二级七和弦（ii7）与副属和弦", "body": "ii7–V7–I 是最经典的和声推进链；副属和弦（如 V/V 即 D 大/属七和弦）能短暂点亮非主调色彩。"},
        {"title": "近关系转调听辨", "body": "音乐从主调平滑滑向属调（上方五度）或关系小调时，留意新导音带来的明暗与中心转移。"},
    ],
    "4.2": [
        {"title": "即兴配伴奏骨架", "body": "利用 I–vi–ii–V7–I 顺阶进行，右手走旋律的同时左手只用 1–2 个音或柱式和弦即可快速搭出完整织体。"},
        {"title": "五音长动机听弹", "body": "听旋律时先抓「起始音 + 最高/最低转折点 + 级进/跳进轮廓」，不要逐个孤立记忆。"},
    ],
    "4.3": [
        {"title": "巴洛克 · 古典 · 浪漫三风格", "body": "巴洛克强调颗粒感与声部清晰（少踏板）；古典讲究对称工整与轻巧透明；浪漫追求歌唱性长线条、丰富踏板与适度 Rubato。"},
        {"title": "触键决定音色", "body": "同样一个音，指尖垂直干脆离键与贴键慢沉产生的音色截然不同。"},
    ],
    "4.4": [
        {"title": "中高级综合视奏", "body": "提前看 1–2 小节（Look ahead），在遇到多升降号和复杂节奏时保持心跳稳度不断拍。"},
        {"title": "Stage 4 终极打磨", "body": "把前面学到的读谱、节奏、和声分析与风格控制全部融进这首收官曲目里。"},
    ],
}


def _build_stage1_4_theory(unit_id: str, rng: random.Random) -> tuple[list[dict], list[dict]]:
    drills: list[dict] = []
    quiz: list[dict] = []

    if unit_id == "1.1":
        for i, m in enumerate(rng.sample([60, 62, 64, 66, 67, 69, 71, 72], 5)):
            drills.append(_make_staff_drill(i, m, "treble"))
        drills.append(_make_chord_drill(0, "G 大三和弦 (G-B-D)", [67, 71, 74]))
        drills.append(_make_ear_choice(0, "听辨这两个音的音程", "大三明亮，纯四稳定，纯五空旷", [60, 65], "P4",
                                       [{"value": "M3", "label": "大三度"}, {"value": "P4", "label": "纯四度"}, {"value": "P5", "label": "纯五度"}]))
        drills.append(_make_ear_choice(1, "听辨这两个音的音程", "比较小三度（柔和）与纯五度", [60, 63], "m3",
                                       [{"value": "m3", "label": "小三度"}, {"value": "M3", "label": "大三度"}, {"value": "P5", "label": "纯五度"}]))
        drills.append(_make_ear_melody(0, [67, 69, 71, 72]))
        quiz = [
            _make_staff_drill(10, 66, "treble"),
            _make_staff_drill(11, 54, "bass"),
            _make_chord_drill(10, "G 大三和弦 (G-B-D)", [67, 71, 74]),
            _make_ear_choice(10, "听辨这两个音的音程", "纯四度 vs 纯五度", [60, 67], "P5",
                             [{"value": "P4", "label": "纯四度"}, {"value": "P5", "label": "纯五度"}, {"value": "M3", "label": "大三度"}]),
            _make_ear_melody(10, [67, 66, 64, 62]),
        ]
    elif unit_id == "1.2":
        for i, m in enumerate([61, 66, 70, 58, 54]):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_chord_drill(0, "F 大三和弦 (F-A-C)", [65, 69, 72]))
        drills.append(_make_chord_drill(1, "A 小三和弦 (A-C-E)", [69, 72, 76]))
        drills.append(_make_ear_choice(0, "听辨这个三和弦的性质", "大三明朗 vs 小三柔和", [[60, 64, 67]], "maj",
                                       [{"value": "maj", "label": "大三和弦"}, {"value": "min", "label": "小三和弦"}]))
        drills.append(_make_ear_choice(1, "听辨这个三和弦的性质", "注意中间三音色彩", [[57, 60, 64]], "min",
                                       [{"value": "maj", "label": "大三和弦"}, {"value": "min", "label": "小三和弦"}]))
        quiz = [
            _make_staff_drill(10, 70, "treble"),
            _make_staff_drill(11, 61, "treble"),
            _make_chord_drill(10, "D 大三和弦 (D-F#-A)", [62, 66, 69]),
            _make_chord_drill(11, "A 小三和弦 (A-C-E)", [57, 60, 64]),
            _make_ear_choice(10, "听辨这个三和弦的性质", "听整体色彩", [[62, 65, 69]], "min",
                             [{"value": "maj", "label": "大三和弦"}, {"value": "min", "label": "小三和弦"}]),
        ]
    elif unit_id == "1.3":
        drills.append(_make_chord_drill(0, "C 大调 I 级 (C-E-G)", [60, 64, 67]))
        drills.append(_make_chord_drill(1, "C 大调 IV 级 (F-A-C)", [65, 69, 72]))
        drills.append(_make_chord_drill(2, "C 大调 V 级 (G-B-D)", [67, 71, 74]))
        drills.append(_make_ear_choice(0, "听这段进行，判断收尾走向", "I → IV → V → I 是否完满落回主音？",
                                       [[60, 64, 67], [65, 69, 72], [67, 71, 74], [60, 64, 67]], "authentic",
                                       [{"value": "authentic", "label": "落回主和弦（完满）"}, {"value": "half", "label": "停在属和弦（未完）"}]))
        drills.append(_make_ear_rhythm(0, [0.0, 1.0, 2.0, 3.0], bpm=72))
        quiz = [
            _make_chord_drill(10, "C 大调 IV 级 (F-A-C)", [65, 69, 72]),
            _make_chord_drill(11, "C 大调 V 级 (G-B-D)", [67, 71, 74]),
            _make_staff_drill(10, 53, "bass"),
            _make_ear_choice(10, "这段进行停在了哪一感？", "注意最后和弦是悬着还是落地",
                             [[60, 64, 67], [65, 69, 72], [67, 71, 74]], "half",
                             [{"value": "authentic", "label": "落回主和弦（完满）"}, {"value": "half", "label": "停在属和弦（未完）"}]),
        ]
    elif unit_id == "1.4":
        for i, m in enumerate(rng.sample([52, 55, 58, 60, 64, 66, 69, 71, 74], 5)):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_ear_melody(0, [60, 64, 67, 65]))
        drills.append(_make_ear_rhythm(0, [0.0, 1.0, 1.5, 2.0, 3.0], bpm=74))
        quiz = [
            _make_staff_drill(10, 58, "bass"),
            _make_staff_drill(11, 66, "treble"),
            _make_chord_drill(10, "G 大三和弦 (G-B-D)", [67, 71, 74]),
            _make_ear_melody(10, [67, 64, 62, 60]),
        ]
    elif unit_id == "2.1":
        drills.append(_make_ear_rhythm(0, [0.0, 1.5, 2.0, 3.0], bpm=76))
        drills.append(_make_ear_rhythm(1, [0.0, 0.5, 1.5, 2.0, 3.0], bpm=76))
        drills.append(_make_ear_rhythm(2, [0.0, 1.0, 1.33, 1.66, 2.0, 3.0], bpm=72))
        for i, m in enumerate([60, 64, 67, 72]):
            drills.append(_make_staff_drill(i, m, "treble"))
        quiz = [
            _make_ear_rhythm(10, [0.0, 1.5, 2.0, 3.0], bpm=76),
            _make_ear_rhythm(11, [0.0, 0.5, 1.5, 2.5, 3.0], bpm=76),
            _make_staff_drill(10, 74, "treble"),
            _make_staff_drill(11, 50, "bass"),
        ]
    elif unit_id == "2.2":
        for i, m in enumerate([61, 63, 66, 68, 70, 51, 56]):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_chord_drill(0, "Bb 大三和弦 (Bb-D-F)", [58, 62, 65]))
        drills.append(_make_chord_drill(1, "Eb 大三和弦 (Eb-G-Bb)", [63, 67, 70]))
        quiz = [
            _make_staff_drill(10, 68, "treble"),
            _make_staff_drill(11, 63, "treble"),
            _make_chord_drill(10, "A 大三和弦 (A-C#-E)", [57, 61, 64]),
            _make_chord_drill(11, "Eb 大三和弦 (Eb-G-Bb)", [63, 67, 70]),
        ]
    elif unit_id == "2.3":
        drills.append(_make_chord_drill(0, "C 大三第一转位 (E-G-C)", [64, 67, 72]))
        drills.append(_make_chord_drill(1, "C 大三第二转位 (G-C-E)", [67, 72, 76]))
        drills.append(_make_ear_choice(0, "听辨终止式类型", "V → I 完满 / → V 半终止 / IV → I 变格",
                                       [[60, 64, 67], [65, 69, 72], [60, 64, 67]], "plagal",
                                       [{"value": "authentic", "label": "正格终止 (V→I)"}, {"value": "half", "label": "半终止 (→V)"}, {"value": "plagal", "label": "变格终止 (IV→I)"}]))
        drills.append(_make_ear_choice(1, "听辨终止式类型", "注意最后两拍的走向",
                                       [[60, 64, 67], [67, 71, 74], [60, 64, 67]], "authentic",
                                       [{"value": "authentic", "label": "正格终止 (V→I)"}, {"value": "half", "label": "半终止 (→V)"}, {"value": "plagal", "label": "变格终止 (IV→I)"}]))
        quiz = [
            _make_chord_drill(10, "C 大三第一转位 (E-G-C)", [64, 67, 72]),
            _make_chord_drill(11, "C 大三第二转位 (G-C-E)", [55, 60, 64]),
            _make_ear_choice(10, "听辨终止式类型", "IV → I 温厚感",
                             [[60, 64, 67], [65, 69, 72], [60, 64, 67]], "plagal",
                             [{"value": "authentic", "label": "正格终止"}, {"value": "half", "label": "半终止"}, {"value": "plagal", "label": "变格终止"}]),
        ]
    elif unit_id == "2.4":
        for i, m in enumerate([51, 54, 58, 63, 66, 70]):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_ear_melody(0, [60, 63, 67, 65]))
        quiz = [
            _make_staff_drill(10, 51, "bass"),
            _make_staff_drill(11, 70, "treble"),
            _make_chord_drill(10, "Bb 大三和弦 (Bb-D-F)", [58, 62, 65]),
            _make_ear_melody(10, [67, 65, 63, 60]),
        ]
    elif unit_id == "3.1":
        for i, m in enumerate([48, 53, 55, 62, 66, 69, 74]):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_ear_melody(0, [60, 64, 62, 65]))
        quiz = [
            _make_staff_drill(10, 53, "bass"),
            _make_staff_drill(11, 66, "treble"),
            _make_ear_melody(10, [67, 64, 65, 62]),
        ]
    elif unit_id == "3.2":
        drills.append(_make_chord_drill(0, "G7 属七和弦 (G-B-D-F)", [55, 59, 62, 65]))
        drills.append(_make_chord_drill(1, "C7 属七和弦 (C-E-G-Bb)", [60, 64, 67, 70]))
        drills.append(_make_ear_choice(0, "听辨四类常见和弦色彩", "大三 / 小三 / 减三 / 属七", [[55, 59, 62, 65]], "dom7",
                                       [{"value": "maj", "label": "大三"}, {"value": "min", "label": "小三"}, {"value": "dim", "label": "减三"}, {"value": "dom7", "label": "属七 (V7)"}]))
        drills.append(_make_ear_choice(1, "听辨四类常见和弦色彩", "注意减三和弦紧张收缩的音响", [[59, 62, 65]], "dim",
                                       [{"value": "maj", "label": "大三"}, {"value": "min", "label": "小三"}, {"value": "dim", "label": "减三"}, {"value": "dom7", "label": "属七 (V7)"}]))
        quiz = [
            _make_chord_drill(10, "G7 属七和弦 (G-B-D-F)", [55, 59, 62, 65]),
            _make_chord_drill(11, "D7 属七和弦 (D-F#-A-C)", [62, 66, 69, 72]),
            _make_ear_choice(10, "听辨和弦色彩", "属七 vs 减三", [[60, 64, 67, 70]], "dom7",
                             [{"value": "maj", "label": "大三"}, {"value": "min", "label": "小三"}, {"value": "dim", "label": "减三"}, {"value": "dom7", "label": "属七"}]),
        ]
    elif unit_id == "3.3":
        for i, m in enumerate([48, 52, 55, 64, 67, 72, 76]):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_ear_melody(0, [64, 67, 72, 71]))
        quiz = [
            _make_staff_drill(10, 52, "bass"),
            _make_staff_drill(11, 76, "treble"),
            _make_ear_melody(10, [60, 67, 64, 62]),
        ]
    elif unit_id == "3.4":
        drills.append(_make_ear_choice(0, "听这段微型结构，判断曲式轮廓", "前两句与后两句是否回归开头动机（ABA vs AB）",
                                       [60, 64, 67, 65, 69, 65, 60, 64, 67], "ABA",
                                       [{"value": "AB", "label": "二段体 (AB)"}, {"value": "ABA", "label": "三段体 (ABA)"}]))
        drills.append(_make_chord_drill(0, "G7 属七和弦 (G-B-D-F)", [55, 59, 62, 65]))
        drills.append(_make_staff_drill(0, 66, "treble"))
        quiz = [
            _make_ear_choice(10, "判断这段乐思的结构", "是否出现再现？",
                             [60, 62, 64, 67, 69, 67], "AB",
                             [{"value": "AB", "label": "二段体 (AB)"}, {"value": "ABA", "label": "三段体 (ABA)"}]),
            _make_chord_drill(10, "C7 属七和弦 (C-E-G-Bb)", [60, 64, 67, 70]),
        ]
    elif unit_id == "4.1":
        drills.append(_make_chord_drill(0, "Dm7 二级七和弦 (D-F-A-C)", [62, 65, 69, 72]))
        drills.append(_make_chord_drill(1, "D7 副属和弦 V7/V (D-F#-A-C)", [62, 66, 69, 72]))
        drills.append(_make_ear_choice(0, "听辨转调方向", "从 C 大调出发，最终停在 G 大调还是 a 小调？",
                                       [[60, 64, 67], [62, 66, 69, 72], [67, 71, 74]], "dominant",
                                       [{"value": "dominant", "label": "转至上方属调 (G大调)"}, {"value": "relative", "label": "转至关系小调 (a小调)"}]))
        drills.append(_make_ear_choice(1, "听辨转调方向", "留意明亮还是柔和暗色调落点",
                                       [[60, 64, 67], [52, 56, 59], [57, 60, 64]], "relative",
                                       [{"value": "dominant", "label": "转至上方属调 (G大调)"}, {"value": "relative", "label": "转至关系小调 (a小调)"}]))
        quiz = [
            _make_chord_drill(10, "Dm7 二级七和弦 (D-F-A-C)", [62, 65, 69, 72]),
            _make_ear_choice(10, "听辨转调方向", "V7/V 指向属调",
                             [[60, 64, 67], [62, 66, 69, 72], [67, 71, 74]], "dominant",
                             [{"value": "dominant", "label": "转至属调"}, {"value": "relative", "label": "转至关系小调"}]),
        ]
    elif unit_id == "4.2":
        drills.append(_make_chord_drill(0, "Am 六级和弦 (A-C-E)", [57, 60, 64]))
        drills.append(_make_chord_drill(1, "Dm7 二级七和弦 (D-F-A-C)", [62, 65, 69, 72]))
        drills.append(_make_ear_melody(0, [60, 64, 67, 69, 67]))
        drills.append(_make_ear_melody(1, [67, 65, 64, 62, 60]))
        quiz = [
            _make_chord_drill(10, "Am 六级和弦 (A-C-E)", [57, 60, 64]),
            _make_ear_melody(10, [60, 62, 64, 67, 64]),
            _make_ear_melody(11, [72, 71, 69, 67, 64]),
        ]
    elif unit_id == "4.3":
        for i, m in enumerate([48, 54, 58, 61, 66, 70, 75]):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_ear_choice(0, "听辨更贴近哪种时期织体", "独立双声部对位清晰推进",
                                       [60, 62, 64, 65, 67, 64, 62, 60], "baroque",
                                       [{"value": "baroque", "label": "巴洛克对位感"}, {"value": "romantic", "label": "浪漫抒情琶音"}]))
        quiz = [
            _make_staff_drill(10, 54, "bass"),
            _make_staff_drill(11, 75, "treble"),
            _make_chord_drill(10, "D7 属七和弦 (D-F#-A-C)", [62, 66, 69, 72]),
        ]
    else:  # 4.4
        for i, m in enumerate([51, 56, 61, 63, 68, 70, 75]):
            drills.append(_make_staff_drill(i, m, "bass" if m < 60 else "treble"))
        drills.append(_make_ear_melody(0, [60, 64, 67, 72, 71]))
        quiz = [
            _make_staff_drill(10, 56, "bass"),
            _make_staff_drill(11, 68, "treble"),
            _make_chord_drill(10, "G7 属七和弦 (G-B-D-F)", [55, 59, 62, 65]),
            _make_ear_melody(10, [64, 67, 72, 69, 67]),
        ]
    return drills, quiz


def _build_stage1_4_perf(unit_id: str) -> list[dict]:
    if unit_id == "1.1":
        return [
            {"id": "p11_warmup", "title": "热身 · G 大调单手音阶", "kind": "warmup", "clef": "treble", "time_sig": "4/4", "target_bpm": 70, "prep_sec": 10, "articulation": "normal",
             "tips": "注意第 7 音升高 F#4，穿指平稳。",
             "notes": _seq([(67,0,1,"R",1),(69,1,1,"R",2),(71,2,1,"R",3),(72,3,1,"R",1),(74,4,1,"R",2),(76,5,1,"R",3),(78,6,1,"R",4),(79,7,1,"R",5)])},
            {"id": "p11_sr", "title": "视奏 · 阿尔贝蒂分解伴奏入门", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 70, "prep_sec": 30, "articulation": "normal",
             "tips": "左手 C-G-E-G 均匀流动，右手稳稳落在第一和第三拍。",
             "notes": _seq([(48,0,1,"L",5),(55,1,1,"L",1),(52,2,1,"L",3),(55,3,1,"L",1),(64,0,2,"R",3),(67,2,2,"R",5),
                            (50,4,1,"L",4),(55,5,1,"L",1),(53,6,1,"L",2),(55,7,1,"L",1),(65,4,2,"R",4),(62,6,2,"R",2),
                            (48,8,4,"L",5),(60,8,4,"R",1)])},
            {"id": "p11_rep", "title": "乐段 · G 调阳光小曲", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": 72, "prep_sec": 15, "articulation": "normal",
             "tips": "右手记得弹 F#4，左手半分解保持轻巧。",
             "notes": _seq([(55,0,2,"L",1),(67,0,1,"R",1),(69,1,1,"R",2),(50,2,2,"L",4),(71,2,1,"R",3),(74,3,1,"R",5),
                            (48,4,2,"L",5),(72,4,1,"R",4),(71,5,1,"R",3),(50,6,2,"L",4),(69,6,1,"R",2),(66,7,1,"R",1),
                            (55,8,4,"L",1),(67,8,4,"R",1)])},
        ]
    if unit_id == "1.2":
        return [
            {"id": "p12_warmup", "title": "热身 · F 大调五指与 Bb", "kind": "warmup", "clef": "treble", "time_sig": "4/4", "target_bpm": 70, "prep_sec": 10, "articulation": "normal",
             "tips": "四指自然落在黑键 Bb4 上。",
             "notes": _seq([(65,0,1,"R",1),(67,1,1,"R",2),(69,2,1,"R",3),(70,3,1,"R",4),(72,4,1,"R",5),(70,5,1,"R",4),(69,6,1,"R",3),(65,7,1,"R",1)])},
            {"id": "p12_sr", "title": "视奏 · a 小调抒情片段", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 72, "prep_sec": 30, "articulation": "normal",
             "tips": "小调色彩略暗，左手稳住低音柱式。",
             "notes": _seq([(57,0,2,"L",1),(69,0,1,"R",1),(72,1,1,"R",3),(52,2,2,"L",5),(71,2,1,"R",2),(69,3,1,"R",1),
                            (53,4,2,"L",4),(65,4,1,"R",2),(64,5,1,"R",1),(52,6,2,"L",5),(64,6,2,"R",1),(57,8,4,"L",1),(69,8,4,"R",1)])},
            {"id": "p12_rep", "title": "乐段 · D 大调春之歌片段", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": 74, "prep_sec": 15, "articulation": "normal",
             "tips": "全曲含 F#，保持明亮流畅。",
             "notes": _seq([(50,0,2,"L",5),(62,0,1,"R",1),(66,1,1,"R",3),(57,2,2,"L",1),(69,2,2,"R",5),
                            (55,4,2,"L",2),(67,4,1,"R",4),(66,5,1,"R",3),(57,6,2,"L",1),(64,6,2,"R",2),(50,8,4,"L",5),(62,8,4,"R",1)])},
        ]
    if unit_id == "1.3":
        return [
            {"id": "p13_warmup", "title": "热身 · I–IV–V–I 柱式连接", "kind": "warmup", "clef": "bass", "time_sig": "4/4", "target_bpm": 72, "prep_sec": 10, "articulation": "normal",
             "tips": "左手稳健连接根音，指尖贴键。",
             "notes": _seq([(48,0,2,"L",5),(53,2,2,"L",2),(55,4,2,"L",1),(48,6,2,"L",5)])},
            {"id": "p13_sr", "title": "视奏 · 正三和弦托底旋律", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 74, "prep_sec": 30, "articulation": "normal",
             "tips": "左手 I-IV-V-I 每小节换一次，右手走八分流动。",
             "notes": _seq([(48,0,4,"L",5),(64,0,1,"R",3),(67,1,1,"R",5),(65,2,1,"R",4),(64,3,1,"R",3),
                            (53,4,4,"L",2),(65,4,1,"R",4),(69,5,1,"R",5),(65,6,2,"R",4),
                            (55,8,4,"L",1),(67,8,1,"R",5),(65,9,1,"R",4),(64,10,1,"R",3),(62,11,1,"R",2),
                            (48,12,4,"L",5),(60,12,4,"R",1)])},
            {"id": "p13_rep", "title": "乐段 · 古典小步舞曲片段 (3/4)", "kind": "repertoire", "clef": "grand", "time_sig": "3/4", "target_bpm": 76, "prep_sec": 15, "articulation": "normal",
             "tips": "3/4 拍第一拍稳重，二三拍轻盈。",
             "notes": _seq([(48,0,3,"L",5),(67,0,1,"R",5),(64,1,1,"R",3),(60,2,1,"R",1),
                            (53,3,3,"L",2),(65,3,1,"R",4),(69,4,1,"R",5),(65,5,1,"R",4),
                            (55,6,3,"L",1),(67,6,2,"R",5),(62,8,1,"R",2),
                            (48,9,3,"L",5),(60,9,3,"R",1)])},
        ]
    if unit_id == "1.4":
        return [
            {"id": "p14_warmup", "title": "热身 · 双手反向五指", "kind": "warmup", "clef": "grand", "time_sig": "4/4", "target_bpm": 74, "prep_sec": 10, "articulation": "normal",
             "tips": "双手对称反向扩展再收回。",
             "notes": _seq([(48,0,1,"L",1),(60,0,1,"R",1),(47,1,1,"L",2),(62,1,1,"R",2),(45,2,1,"L",3),(64,2,1,"R",3),(43,3,1,"L",5),(67,3,1,"R",5),(48,4,4,"L",1),(60,4,4,"R",1)])},
            {"id": "p14_sr", "title": "视奏 · Stage 1 综合 8 小节", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 74, "prep_sec": 30, "articulation": "normal",
             "tips": "错音不停车，把呼吸留在第 4 和第 8 小节尾。",
             "notes": _seq([(55,0,2,"L",1),(67,0,1,"R",1),(71,1,1,"R",3),(50,2,2,"L",4),(74,2,2,"R",5),
                            (48,4,2,"L",5),(72,4,1,"R",4),(71,5,1,"R",3),(50,6,2,"L",4),(69,6,2,"R",2),
                            (55,8,4,"L",1),(67,8,4,"R",1)])},
            {"id": "p14_rep", "title": "代表乐段 · 摇篮小曲", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": 76, "prep_sec": 15, "articulation": "normal",
             "tips": "注意连贯呼吸，左手柔和。",
             "notes": _seq([(48,0,2,"L",5),(55,2,2,"L",1),(64,0,1.5,"R",3),(67,1.5,0.5,"R",5),(65,2,2,"R",4),
                            (53,4,2,"L",2),(55,6,2,"L",1),(64,4,1,"R",3),(62,5,1,"R",2),(60,6,2,"R",1),
                            (48,8,4,"L",5),(60,8,4,"R",1)])},
        ]
    if unit_id == "2.1":
        return [
            {"id": "p21_warmup", "title": "热身 · 附点节奏单手稳拍", "kind": "warmup", "clef": "treble", "time_sig": "4/4", "target_bpm": 76, "prep_sec": 10, "articulation": "normal",
             "tips": "心里默数 1 & 2 &，附点拉足 1.5 拍。",
             "notes": _seq([(60,0,1.5,"R",1),(62,1.5,0.5,"R",2),(64,2,1.5,"R",3),(65,3.5,0.5,"R",4),(67,4,4,"R",5)])},
            {"id": "p21_sr", "title": "视奏 · 切分律动片段", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 76, "prep_sec": 30, "articulation": "normal",
             "tips": "左手稳定打 1-2-3-4 拍，右手走出切分感。",
             "notes": _seq([(48,0,2,"L",5),(55,2,2,"L",1),(64,0,0.5,"R",3),(67,0.5,1.5,"R",5),(65,2,1,"R",4),(64,3,1,"R",3),
                            (48,4,4,"L",5),(62,4,1.5,"R",2),(60,5.5,0.5,"R",1),(60,6,2,"R",1)])},
            {"id": "p21_rep", "title": "乐段 · 附点进行曲", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": 78, "prep_sec": 15, "articulation": "normal",
             "tips": "附点干脆有力，不要拖泥带水。",
             "notes": _seq([(48,0,2,"L",5),(60,0,1.5,"R",1),(64,1.5,0.5,"R",3),(55,2,2,"L",1),(67,2,1.5,"R",5),(64,3.5,0.5,"R",3),
                            (53,4,2,"L",2),(65,4,1,"R",4),(64,5,1,"R",3),(55,6,2,"L",1),(62,6,2,"R",2),(48,8,4,"L",5),(60,8,4,"R",1)])},
        ]
    if unit_id == "2.2":
        return [
            {"id": "p22_warmup", "title": "热身 · Bb 大调上行骨架", "kind": "warmup", "clef": "treble", "time_sig": "4/4", "target_bpm": 76, "prep_sec": 10, "articulation": "normal",
             "tips": "盯住 Bb4 与 Eb5 两个降号。",
             "notes": _seq([(70,0,1,"R",2),(72,1,1,"R",1),(74,2,1,"R",2),(75,3,1,"R",3),(77,4,2,"R",4),(70,6,2,"R",1)])},
            {"id": "p22_sr", "title": "视奏 · 临时升降号短曲", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 78, "prep_sec": 30, "articulation": "normal",
             "tips": "出现 F#4 和 Bb3 时别犹豫。",
             "notes": _seq([(48,0,2,"L",5),(64,0,1,"R",3),(66,1,1,"R",4),(55,2,2,"L",1),(67,2,2,"R",5),
                            (58,4,2,"L",2),(69,4,1,"R",4),(67,5,1,"R",3),(55,6,2,"L",1),(62,6,2,"R",2),(48,8,4,"L",5),(60,8,4,"R",1)])},
            {"id": "p22_rep", "title": "乐段 · Eb 调夜风小品", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": 80, "prep_sec": 15, "articulation": "normal",
             "tips": "Eb、Ab、Bb 三个黑键位置提前摆好手型。",
             "notes": _seq([(51,0,4,"L",5),(63,0,1,"R",1),(67,1,1,"R",3),(70,2,2,"R",5),
                            (56,4,4,"L",2),(68,4,1,"R",4),(67,5,1,"R",3),(65,6,2,"R",2),(51,8,4,"L",5),(63,8,4,"R",1)])},
        ]
    if unit_id == "2.3":
        return [
            {"id": "p23_warmup", "title": "热身 · 三和弦原位与转位跳转", "kind": "warmup", "clef": "treble", "time_sig": "4/4", "target_bpm": 78, "prep_sec": 10, "articulation": "normal",
             "tips": "依次按出原位与第一转位分解。",
             "notes": _seq([(60,0,1,"R",1),(64,1,1,"R",2),(67,2,1,"R",4),(72,3,1,"R",5),(67,4,1,"R",3),(64,5,1,"R",2),(60,6,2,"R",1)])},
            {"id": "p23_sr", "title": "视奏 · 转位低音平稳进行", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 80, "prep_sec": 30, "articulation": "normal",
             "tips": "左手低音按 C-E-F-G 平顺上行。",
             "notes": _seq([(48,0,2,"L",5),(67,0,1,"R",4),(64,1,1,"R",2),(52,2,2,"L",3),(67,2,2,"R",4),
                            (53,4,2,"L",2),(69,4,1,"R",5),(65,5,1,"R",2),(55,6,2,"L",1),(62,6,2,"R",1),(48,8,4,"L",5),(60,8,4,"R",1)])},
            {"id": "p23_rep", "title": "乐段 · 柔板终止式练习", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": 80, "prep_sec": 15, "articulation": "normal",
             "tips": "体会第 4 小节正格终止的圆满落定。",
             "notes": _seq([(48,0,4,"L",5),(64,0,2,"R",3),(67,2,2,"R",5),(53,4,2,"L",2),(69,4,2,"R",5),(55,6,2,"L",1),(67,6,1,"R",4),(65,7,1,"R",3),(48,8,4,"L",5),(64,8,4,"R",3)])},
        ]
    if unit_id == "2.4":
        return [
            {"id": "p24_warmup", "title": "热身 · 左右手交替对话", "kind": "warmup", "clef": "grand", "time_sig": "4/4", "target_bpm": 80, "prep_sec": 10, "articulation": "normal",
             "tips": "两手保持相同音色与稳定拍点。",
             "notes": _seq([(60,0,1,"R",1),(64,1,1,"R",3),(55,2,1,"L",1),(52,3,1,"L",3),(65,4,1,"R",4),(62,5,1,"R",2),(48,6,2,"L",5)])},
            {"id": "p24_sr", "title": "视奏 · 独立声部 8 小节", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": 80, "prep_sec": 30, "articulation": "normal",
             "tips": "不要被左手的反向运动带偏右手。",
             "notes": _seq([(48,0,1,"L",5),(50,1,1,"L",4),(52,2,1,"L",3),(53,3,1,"L",2),(67,0,2,"R",5),(64,2,2,"R",3),
                            (55,4,2,"L",1),(53,6,2,"L",2),(65,4,1,"R",4),(64,5,1,"R",3),(62,6,2,"R",2),(48,8,4,"L",5),(60,8,4,"R",1)])},
            {"id": "p24_rep", "title": "代表乐段 · Stage 2 小奏鸣曲主题", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": 82, "prep_sec": 15, "articulation": "normal",
             "tips": "粒粒清楚，强弱分明。",
             "notes": _seq([(48,0,2,"L",5),(60,0,1,"R",1),(64,1,0.5,"R",3),(67,1.5,0.5,"R",5),(55,2,2,"L",1),(65,2,1,"R",4),(64,3,1,"R",3),
                            (53,4,2,"L",2),(62,4,1,"R",2),(65,5,1,"R",4),(55,6,2,"L",1),(64,6,1,"R",3),(62,7,1,"R",2),(48,8,4,"L",5),(60,8,4,"R",1)])},
        ]
    if unit_id in ("3.1", "3.2", "3.3", "3.4"):
        bpm = {"3.1": 82, "3.2": 84, "3.3": 86, "3.4": 88}[unit_id]
        return [
            {"id": f"p{unit_id.replace('.','')}_warmup", "title": f"热身 · Stage 3 声部独立 ({unit_id})", "kind": "warmup", "clef": "grand", "time_sig": "4/4", "target_bpm": bpm, "prep_sec": 10, "articulation": "normal",
             "tips": "两声部各自清晰呼吸，右手突出声部轮廓。",
             "notes": _seq([(48,0,2,"L",5),(67,0,1,"R",4),(65,1,1,"R",3),(50,2,2,"L",4),(64,2,1,"R",2),(62,3,1,"R",1),(52,4,2,"L",3),(60,4,2,"R",1),(55,6,2,"L",1),(59,6,2,"R",2),(48,8,4,"L",5),(60,8,4,"R",1)])},
            {"id": f"p{unit_id.replace('.','')}_sr", "title": f"视奏 · 二声部/属七综合 ({unit_id})", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": bpm, "prep_sec": 30, "articulation": "normal",
             "tips": "保持稳拍推进，留意属七色彩与两手对位。",
             "notes": _seq([(48,0,1,"L",5),(52,1,1,"L",3),(55,2,2,"L",1),(64,0,2,"R",3),(67,2,1,"R",5),(65,3,1,"R",4),
                            (55,4,2,"L",1),(59,6,2,"L",2),(65,4,1,"R",4),(64,5,1,"R",3),(62,6,2,"R",2),(48,8,4,"L",5),(60,8,4,"R",1)])},
            {"id": f"p{unit_id.replace('.','')}_rep", "title": f"乐段 · Stage 3 复调与歌唱 ({unit_id})", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": bpm, "prep_sec": 15, "articulation": "normal",
             "tips": "左手稳健连贯，右手体现乐句呼吸与ABA轮廓。",
             "notes": _seq([(48,0,2,"L",5),(64,0,1,"R",3),(67,1,1,"R",5),(53,2,2,"L",2),(69,2,1,"R",5),(65,3,1,"R",3),
                            (55,4,2,"L",1),(65,4,1,"R",4),(62,5,1,"R",2),(55,6,2,"L",1),(64,6,1,"R",3),(62,7,1,"R",2),
                            (48,8,2,"L",5),(64,8,1,"R",3),(67,9,1,"R",5),(55,10,2,"L",1),(62,10,2,"R",2),(48,12,4,"L",5),(60,12,4,"R",1)])},
        ]
    # Stage 4 (4.1 - 4.4)
    bpm4 = {"4.1": 88, "4.2": 90, "4.3": 92, "4.4": 96}.get(unit_id, 90)
    return [
        {"id": f"p{unit_id.replace('.','')}_warmup", "title": f"热身 · ii7–V7–I 和声骨架 ({unit_id})", "kind": "warmup", "clef": "grand", "time_sig": "4/4", "target_bpm": bpm4, "prep_sec": 10, "articulation": "normal",
         "tips": "感受二级到属七再到主和弦的流畅解决。",
         "notes": _seq([(50,0,2,"L",4),(65,0,1,"R",2),(69,1,1,"R",4),(55,2,2,"L",1),(65,2,1,"R",2),(62,3,1,"R",1),(48,4,4,"L",5),(64,4,4,"R",3)])},
        {"id": f"p{unit_id.replace('.','')}_sr", "title": f"视奏 · 多升降号转调片段 ({unit_id})", "kind": "sight_reading", "clef": "grand", "time_sig": "4/4", "target_bpm": bpm4, "prep_sec": 30, "articulation": "normal",
         "tips": "提前扫视下一小节升降号，节奏不断拍。",
         "notes": _seq([(48,0,2,"L",5),(64,0,1,"R",3),(67,1,1,"R",5),(50,2,2,"L",4),(66,2,1,"R",4),(69,3,1,"R",5),
                        (55,4,2,"L",1),(67,4,1,"R",4),(65,5,1,"R",3),(55,6,2,"L",1),(62,6,2,"R",2),(48,8,4,"L",5),(60,8,4,"R",1)])},
        {"id": f"p{unit_id.replace('.','')}_rep", "title": f"代表乐段 · Stage 4 风格演绎 ({unit_id})", "kind": "repertoire", "clef": "grand", "time_sig": "4/4", "target_bpm": bpm4, "prep_sec": 15, "articulation": "normal",
         "tips": "兼顾风格触键、和声色彩与完整乐句张力。",
         "notes": _seq([(48,0,2,"L",5),(64,0,1,"R",3),(67,1,0.5,"R",5),(72,1.5,0.5,"R",5),(57,2,2,"L",2),(71,2,1,"R",4),(69,3,1,"R",3),
                        (50,4,2,"L",4),(65,4,1,"R",2),(69,5,1,"R",4),(55,6,2,"L",1),(67,6,1,"R",3),(65,7,1,"R",2),
                        (48,8,2,"L",5),(64,8,1,"R",3),(67,9,1,"R",5),(55,10,2,"L",1),(62,10,1,"R",2),(65,11,1,"R",4),(48,12,4,"L",5),(60,12,4,"R",1)])},
    ]


def generate_music_theory_session(unit_id: str, weak_items: list[dict] | None = None, seed: int | None = None) -> dict:
    from .music_procedural import generate_dynamic_theory_session

    return generate_dynamic_theory_session(unit_id, weak_items=weak_items, seed=seed)


def generate_music_performance_session(unit_id: str, seed: int | None = None) -> dict:
    from .music_procedural import generate_sight_reading

    uid = str(unit_id or "0.1")
    if uid.startswith("0.") and uid != "0.exam":
        sess = _gen_perf_s0(uid, seed=seed)
    else:
        meta = get_unit_meta(uid)
        sess = {
            "unit_id": uid,
            "title": f"Unit {uid} · {meta['title']}",
            "exercises": _build_stage1_4_perf(uid),
        }
    # 视奏槽位替换为程序化不重样新谱
    sr = generate_sight_reading(uid, seed=seed)
    exercises = list(sess.get("exercises") or [])
    replaced = False
    for idx, ex in enumerate(exercises):
        if ex.get("kind") == "sight_reading":
            exercises[idx] = sr
            replaced = True
            break
    if not replaced:
        exercises.insert(1 if len(exercises) >= 1 else 0, sr)
    sess["exercises"] = exercises
    return sess


def generate_stage_exam(stage: int = 0, seed: int | None = None) -> dict:
    st = max(0, min(4, int(stage)))
    if st == 0:
        return generate_stage0_exam(seed=seed)
    rng = random.Random(seed if seed is not None else 2026 + st)
    exam_meta = STAGE_EXAMS[st]
    last_unit = f"{st}.4"
    drills, quiz = _build_stage1_4_theory(last_unit, rng)
    perf_exercises = _build_stage1_4_perf(last_unit)
    return {
        "unit_id": exam_meta["id"],
        "title": exam_meta["title"],
        "theory_drills": drills + quiz,
        "exercises": perf_exercises,
    }
