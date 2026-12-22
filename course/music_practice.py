# -*- coding: utf-8 -*-
"""音乐素养混合练习生成管线：AI 设计练习单 + 程序化乐谱/题库合成 + 硬校验兜底。

设计原则：
1. AI 绝不直接输出裸 MIDI 音符，只输出结构化教学设计单 JSON（情绪、情境、拍号、BPM、织体、力度弧线、步骤等）。
2. 所有 AI 参数必须经 sanitize_music_design_brief 钳制在单元白名单（STAGE0_MUSIC_RULES / practice_spec.allowed_range）内。
3. 真实音符与练耳题统一由程序化引擎合成，并经 validate_generated_score 硬校验；一旦校验失败立即回退到纯默认规则。
"""

from __future__ import annotations

import copy
import json
import random
import re
from typing import Any

from .course_ai import PERSONAL_USE_COPYRIGHT_NOTE
from .music_procedural import (
    STAGE0_MUSIC_RULES,
    _STAGE0_TRIADS,
    _VALID_DYNAMICS,
    _clamp_bpm,
    _parse_beats_per_bar,
    _resolve_seed,
    generate_dynamic_theory_session,
    generate_sight_reading,
    validate_generated_score,
)
from .practice_spec import (
    build_practice_prompt_context,
    get_unit_practice_spec,
    normalize_practice_mode,
)

# 音乐混合练习支持的任务类型枚举
MUSIC_TASK_TYPES: tuple[str, ...] = (
    "sight_reading",
    "rhythm",
    "aural",
    "harmony_improv",
    "fingering_interpretation",
    "theory_drill",
)

# AI 设计单允许的默认文本上限
_MAX_TEXT_LEN = 120
_MAX_LIST_ITEMS = 6

# 各单元自动选择任务类型的默认推荐顺序
_UNIT_DEFAULT_TASK_TYPE: dict[str, str] = {
    "0.1": "sight_reading",
    "0.2": "rhythm",
    "0.3": "sight_reading",
    "0.4": "rhythm",
    "0.5": "sight_reading",
    "0.6": "fingering_interpretation",
    "0.7": "fingering_interpretation",
    "0.8": "aural",
    "0.9": "harmony_improv",
    "0.10": "fingering_interpretation",
    "0.exam": "sight_reading",
}

_MODE_TASK_HINTS: dict[str, tuple[str, ...]] = {
    "similar": ("sight_reading", "theory_drill"),
    "variant": ("harmony_improv", "rhythm", "fingering_interpretation"),
    "targeted_weak": ("theory_drill", "aural", "rhythm"),
    "stretch": ("fingering_interpretation", "sight_reading"),
    "mixed": ("sight_reading", "harmony_improv"),
    "delayed_novel": ("sight_reading", "aural"),
}


def _extract_json_obj(raw: str) -> dict[str, Any] | None:
    """从模型回复文本中稳健提取首个 JSON 对象。"""
    text = str(raw or "").strip()
    if not text:
        return None
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return None
    try:
        obj = json.loads(match.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _clean_str(val: Any, max_len: int = _MAX_TEXT_LEN) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip()[:max_len]


def _clean_str_list(val: Any, max_items: int = _MAX_LIST_ITEMS, max_len: int = 80) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for item in val:
        s = _clean_str(item, max_len)
        if s and s not in out:
            out.append(s)
        if len(out) >= max_items:
            break
    return out


def _rule_for_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """根据统一教学规约获取对应的 Stage 0 规则（Stage 1–4 返回通用安全边界）。"""
    uid = str(spec.get("unit_id") or "0.1").strip()
    if uid in STAGE0_MUSIC_RULES:
        return STAGE0_MUSIC_RULES[uid]
    allowed = spec.get("allowed_range") or {}
    base_bpm = int(allowed.get("target_bpm") or 72)
    return {
        "title": str(spec.get("title") or uid),
        "clef": "grand",
        "time_sigs": ["4/4"],
        "key": "C_maj",
        "rh_range": [60, 79],
        "lh_range": [43, 59],
        "rhythm": "dotted",
        "bpm": [max(52, base_bpm - 10), min(116, base_bpm + 12)],
        "default_bpm": base_bpm,
        "articulation": "normal",
        "allow_dynamics": True,
        "textures": ["alberti", "broken", "block", "counterpoint"],
    }


def _normalize_task_type(task_type: str | None, unit_id: str, practice_mode: str) -> str:
    """将请求的任务类型归一化到 MUSIC_TASK_TYPES，auto 时结合单元与模式挑选。"""
    key = str(task_type or "auto").strip().lower()
    if key in MUSIC_TASK_TYPES:
        return key
    if unit_id in _UNIT_DEFAULT_TASK_TYPE and practice_mode in ("similar", "delayed_novel", "revisit", "redo"):
        return _UNIT_DEFAULT_TASK_TYPE[unit_id]
    if unit_id in ("0.9", "0.10") and practice_mode in ("variant", "mixed"):
        return "harmony_improv"
    if unit_id in ("0.6", "0.7", "0.10") and practice_mode in ("stretch", "variant"):
        return "fingering_interpretation"
    if unit_id in ("0.2", "0.4"):
        return "rhythm"
    if unit_id == "0.8":
        return "aural"
    candidates = _MODE_TASK_HINTS.get(practice_mode) or ("sight_reading",)
    return _UNIT_DEFAULT_TASK_TYPE.get(unit_id, candidates[0])


def sanitize_music_design_brief(raw: dict[str, Any] | None, spec: dict[str, Any]) -> dict[str, Any]:
    """将 AI 返回的练习设计单严格钳制在单元白名单内，剔除一切越级或非法参数。"""
    data = raw if isinstance(raw, dict) else {}
    uid = str(spec.get("unit_id") or "0.1").strip()
    allowed = spec.get("allowed_range") or {}
    rule = _rule_for_spec(spec)

    allowed_time_sigs = list(allowed.get("time_sigs") or rule.get("time_sigs") or ["4/4"])
    raw_ts = _clean_str(data.get("time_sig"), 8)
    time_sig = raw_ts if raw_ts in allowed_time_sigs else allowed_time_sigs[0]

    bpm_range = allowed.get("bpm") or rule.get("bpm") or [60, 72]
    bpm_lo, bpm_hi = int(bpm_range[0]), int(bpm_range[1])
    default_bpm = int(rule.get("default_bpm") or (bpm_lo + bpm_hi) // 2)
    bpm = _clamp_bpm(data.get("bpm"), bpm_lo, bpm_hi, default_bpm)

    allowed_textures = list(rule.get("textures") or ["single_rh"])
    raw_tex = _clean_str(data.get("texture"), 40)
    texture = raw_tex if raw_tex in allowed_textures else allowed_textures[0]

    # 仅保留合法力度记号；不支持力度的单元直接清空
    dyn_plan: list[str] = []
    if rule.get("allow_dynamics"):
        raw_dyn = data.get("dynamics_plan")
        tokens: list[str] = []
        if isinstance(raw_dyn, list):
            tokens = [str(x or "").strip() for x in raw_dyn]
        elif isinstance(raw_dyn, str):
            tokens = [x.strip() for x in raw_dyn.replace("→", ",").replace("->", ",").replace(" ", ",").split(",")]
        for tok in tokens:
            if tok in _VALID_DYNAMICS and tok not in dyn_plan:
                dyn_plan.append(tok)
        if not dyn_plan:
            dyn_plan = ["mp", "mf", "cresc.", "f", "dim."]

    raw_task = _clean_str(data.get("task_type"), 40).lower()
    task_type = raw_task if raw_task in MUSIC_TASK_TYPES else _UNIT_DEFAULT_TASK_TYPE.get(uid, "sight_reading")
    # 0.1–0.5 严禁安排双手和声即兴或超纲织体
    if uid in ("0.1", "0.2", "0.3", "0.4", "0.5") and task_type == "harmony_improv":
        task_type = "sight_reading" if uid != "0.2" else "rhythm"

    title = _clean_str(data.get("title"), 60) or f"Unit {uid} · {spec.get('title') or rule.get('title')}"
    mood = _clean_str(data.get("mood"), 40) or "稳健清晰"
    scenario = _clean_str(data.get("musical_scenario"), 120) or "日常钢琴基本功与视奏训练"
    goal = _clean_str(data.get("goal"), 120) or _clean_str(spec.get("objective"), 120) or "按单元标准稳拍完成练习"
    rhythm_focus = _clean_str(data.get("rhythm_focus"), 80) or f"保持 {time_sig} 拍号重音与稳定脉动"
    practice_steps = _clean_str_list(data.get("practice_steps"), max_items=5, max_len=90)
    if not practice_steps:
        practice_steps = [
            f"先以 {max(48, bpm - 8)} BPM 慢速分手看清音高与节奏型。",
            f"跟着节拍器在 {bpm} BPM 下完整走一遍，错音不停车。",
            "回听并检查薄弱小节，单独重复 3 遍稳定收束。",
        ]
    self_check_focus = _clean_str_list(data.get("self_check_focus"), max_items=5, max_len=80)
    if not self_check_focus:
        self_check_focus = [
            "拍子是否均匀、每小节重音是否清晰",
            "音高与指法是否准确无明显错漏",
            "手腕与肩膀是否保持放松",
        ]

    # 记录被钳制的字段，便于调试与透明展示
    clamped_fields: list[str] = []
    if raw_ts and raw_ts != time_sig:
        clamped_fields.append("time_sig")
    if data.get("bpm") is not None:
        try:
            raw_bpm_val = int(round(float(data["bpm"])))
            if raw_bpm_val != bpm:
                clamped_fields.append("bpm")
        except Exception:
            clamped_fields.append("bpm")
    if raw_tex and raw_tex != texture:
        clamped_fields.append("texture")
    if raw_task and raw_task != task_type:
        clamped_fields.append("task_type")
    if not rule.get("allow_dynamics") and data.get("dynamics_plan"):
        clamped_fields.append("dynamics_plan")

    return {
        "title": title,
        "mood": mood,
        "musical_scenario": scenario,
        "goal": goal,
        "time_sig": time_sig,
        "bpm": bpm,
        "rhythm_focus": rhythm_focus,
        "texture": texture,
        "dynamics_plan": dyn_plan,
        "task_type": task_type,
        "practice_steps": practice_steps,
        "self_check_focus": self_check_focus,
        "clamped_fields": clamped_fields,
    }


def _build_harmony_improv_exercise(
    unit_id: str,
    design_brief: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    """为 0.9 / 0.10 / 0.exam 及高阶单元生成左手 I–IV–V–I 低音骨架 + 右手和弦内音旋律提示框。"""
    rng = random.Random(seed ^ 0x51A7)
    rule = STAGE0_MUSIC_RULES.get(unit_id, STAGE0_MUSIC_RULES["0.9"])
    time_sig = design_brief["time_sig"]
    beats_per_bar = _parse_beats_per_bar(time_sig)
    bpm = int(design_brief["bpm"])
    triad_by_sym = {sym: (lbl, ms, lh_root) for lbl, sym, ms, lh_root in _STAGE0_TRIADS}
    progression = rng.choice([
        ["C", "F", "G", "C"],
        ["C", "Dm", "G", "C"],
        ["C", "Am", "F", "C"],
    ])
    notes: list[dict[str, Any]] = []
    improv_boxes: list[dict[str, Any]] = []
    beat = 0.0
    for bi, sym in enumerate(progression):
        lbl, triad_ms, lh_root = triad_by_sym[sym]
        notes.append({
            "midi": int(lh_root),
            "beat": round(beat, 6),
            "dur": float(beats_per_bar),
            "hand": "L",
            "dyn": "mp" if bi == 0 else ("p" if bi == 3 else ""),
        })
        if not notes[-1]["dyn"]:
            del notes[-1]["dyn"]
        # 右手提供和弦内音示范引导（第 1 拍根/三音长音 + 后续自由旋律提示）
        guide_note = triad_ms[0] if bi in (0, 3) else triad_ms[1]
        if beats_per_bar == 4:
            notes.append({"midi": int(guide_note), "beat": round(beat, 6), "dur": 2.0, "hand": "R", "dyn": "mf"})
            notes.append({"midi": int(triad_ms[2]), "beat": round(beat + 2.0, 6), "dur": 2.0, "hand": "R"})
        else:
            notes.append({"midi": int(guide_note), "beat": round(beat, 6), "dur": float(beats_per_bar), "hand": "R", "dyn": "mf"})
        improv_boxes.append({
            "bar": bi + 1,
            "chord": sym,
            "label": lbl,
            "allowed_midis": list(triad_ms),
            "hint": f"第 {bi + 1} 小节左手稳住低音 {sym}，右手可自由选用和弦内音 {triad_ms} 组织短乐句。",
        })
        beat += float(beats_per_bar)

    return {
        "id": f"hi_{unit_id.replace('.', '_')}_{seed % 100000}",
        "title": f"和声骨架与即兴 · {design_brief['title']}",
        "kind": "harmony_improv",
        "unit_id": unit_id,
        "clef": "grand",
        "time_sig": time_sig,
        "key": str(rule.get("key") or "C_maj"),
        "target_bpm": bpm,
        "prep_sec": 20,
        "articulation": "normal",
        "texture": "chord_bass_melody",
        "tips": "先跟稳左手 I–IV–V–I 低音长音，再尝试在每小节提示框的和弦内音中做 2–4 音即兴呼应。",
        "notes": notes,
        "improv_boxes": improv_boxes,
        "seed": seed,
        "auto_generated": True,
    }


def _build_fingering_interpretation_exercise(
    unit_id: str,
    design_brief: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    """生成带指法（finger）与力度/触键表情（dyn/staccato/articulation）的演绎任务。"""
    sr = generate_sight_reading(unit_id, seed=seed ^ 0x33C1, design_brief=design_brief)
    sr["id"] = f"fi_{unit_id.replace('.', '_')}_{seed % 100000}"
    sr["kind"] = "fingering_interpretation"
    sr["title"] = f"指法与演绎 · {design_brief['title']}"
    rule = STAGE0_MUSIC_RULES.get(unit_id, STAGE0_MUSIC_RULES["0.1"])
    dyn_plan = design_brief.get("dynamics_plan") or ["mp", "mf", "cresc.", "f", "dim.", "mp"]
    beats_per_bar = _parse_beats_per_bar(sr.get("time_sig") or "4/4")

    # 仅在允许力度的单元标记力度弧线，确保不越级
    seen_rh_bars: set[int] = set()
    for n in sr.get("notes") or []:
        if not isinstance(n, dict) or n.get("rest"):
            continue
        midi = int(n.get("midi") or 60)
        hand = n.get("hand") or "R"
        beat = float(n.get("beat") or 0.0)
        bar_idx = int((beat + 1e-4) // beats_per_bar)
        # 若音符缺少指法标注，按 C 五指位/相对跨度补齐合理建议指法
        if "finger" not in n:
            if hand == "R":
                if 60 <= midi <= 67:
                    n["finger"] = {60: 1, 62: 2, 64: 3, 65: 4, 67: 5}.get(midi, 3)
                else:
                    n["finger"] = max(1, min(5, 1 + ((midi - 60) % 5)))
            else:
                n["finger"] = max(1, min(5, 5 - ((midi - 48) % 5)))
        if rule.get("allow_dynamics") and hand == "R" and bar_idx not in seen_rh_bars:
            seen_rh_bars.add(bar_idx)
            n["dyn"] = dyn_plan[min(bar_idx, len(dyn_plan) - 1)]
        if rule.get("articulation") == "legato_staccato" and hand == "R" and float(n.get("dur") or 1.0) <= 1.0 and bar_idx == 1:
            n["staccato"] = True

    sr["tips"] = (
        f"请按谱面指法（1–5）与触键提示完成演绎；情绪方向：{design_brief['mood']}。"
        if not rule.get("allow_dynamics")
        else f"请按指法与力度计划（{' → '.join(dyn_plan[:5])}）演奏，突出右手歌唱性与声部对比。"
    )
    sr["interpretation_plan"] = {
        "mood": design_brief["mood"],
        "dynamics_plan": list(dyn_plan) if rule.get("allow_dynamics") else [],
        "articulation": str(sr.get("articulation") or "normal"),
        "focus_steps": list(design_brief.get("practice_steps") or []),
    }
    return sr


def _build_default_fallback_score(unit_id: str, seed: int) -> dict[str, Any]:
    """当校验发现任何错误时，回到纯默认安全规则生成的兜底乐谱。"""
    return generate_sight_reading(unit_id, seed=seed, design_brief=None)


def _assemble_music_session(
    spec: dict[str, Any],
    design_brief: dict[str, Any],
    *,
    source: str,
    practice_mode: str,
    task_type: str,
    weak_tags: list[str] | None,
    seed: int,
    fallback_note: str = "",
) -> dict[str, Any]:
    """根据已清洗的设计单合成乐谱、乐理练耳题并完成硬校验。"""
    uid = str(spec.get("unit_id") or "0.1").strip()
    exercises: list[dict[str, Any]] = []
    validation_errors: list[str] = []

    sr_ex = generate_sight_reading(uid, seed=seed, design_brief=design_brief)
    exercises.append(sr_ex)

    if task_type == "harmony_improv" and uid in ("0.9", "0.10", "0.exam"):
        exercises.append(_build_harmony_improv_exercise(uid, design_brief, seed))
    elif task_type == "fingering_interpretation":
        exercises.append(_build_fingering_interpretation_exercise(uid, design_brief, seed))

    # 硬校验所有生成乐谱；如有错误立即回退至默认安全规则
    note_acc = fallback_note
    for idx, ex in enumerate(exercises):
        errs = validate_generated_score(ex, uid)
        if errs:
            safe_ex = _build_default_fallback_score(uid, seed + idx + 17)
            safe_errs = validate_generated_score(safe_ex, uid)
            exercises[idx] = safe_ex
            if not note_acc:
                note_acc = f"第 {idx + 1} 首乐谱未通过硬校验，已回退默认规则。"
            source = "procedural"
            validation_errors.extend(safe_errs)

    theory = generate_dynamic_theory_session(uid, weak_items=None, seed=seed, design_brief=design_brief)
    drills = list(theory.get("drills") or [])
    quiz = list(theory.get("quiz") or [])

    return {
        "source": source,
        "unit_id": uid,
        "origin_unit": uid,
        "title": design_brief["title"],
        "practice_mode": practice_mode,
        "task_type": task_type,
        "design_brief": design_brief,
        "exercises": exercises,
        "drills": drills,
        "quiz": quiz,
        "concept_cards": copy.deepcopy(theory.get("concept_cards") or []),
        "validation_errors": validation_errors,
        "fallback_note": note_acc,
        "weak_tags": list(weak_tags or []),
        "seed": seed,
        "study_minutes": int(spec.get("study_minutes") or spec.get("estimated_minutes") or 35),
        "practice_minutes": int(spec.get("practice_minutes") or 120),
    }


def _call_music_design_ai(
    chat_fn: Any,
    profile: dict[str, Any] | None,
    system_prompt: str,
    user_prompt: str,
) -> str:
    """兼容 ai_assist.chat_messages、course_ai.make_chat_fn 与两参测试桩的统一调用包装。"""
    messages = [{"role": "user", "content": user_prompt}]
    try:
        res = chat_fn(
            dict(profile, _task="音乐练习设计", _task_effort="medium", _course=True) if profile else profile,
            system_prompt,
            messages,
            temperature=0.7,
            max_tokens=900,
            timeout=30,
        )
    except TypeError:
        try:
            res = chat_fn(system_prompt, user_prompt)
        except TypeError:
            res = chat_fn(profile, system_prompt, messages)
    if isinstance(res, tuple):
        return str(res[0] or "")
    return str(res or "")


def _build_music_design_prompts(
    spec: dict[str, Any],
    practice_mode: str,
    task_type: str,
    *,
    weak_tags: list[str] | None = None,
    avoid_titles: list[str] | None = None,
) -> tuple[str, str]:
    """组装约束 AI 只输出结构化设计单 JSON、严禁输出裸音符的提示词。"""
    rule = _rule_for_spec(spec)
    allowed = spec.get("allowed_range") or {}
    context = build_practice_prompt_context(
        spec,
        practice_mode,
        weak_tags=weak_tags,
        avoid_families=avoid_titles,
    )
    system_prompt = (
        "你是音乐素养教研助手，只负责为钢琴学习者设计本单元的结构化练习设计单 JSON。"
        f"{PERSONAL_USE_COPYRIGHT_NOTE}\n"
        "硬性约束：\n"
        "1. 严禁直接输出任何 MIDI 数字、音符数组或五线谱代码；真实乐谱由本地程序化引擎合成。\n"
        "2. 严格遵守当前单元的拍号、BPM、织体与力度边界，不得引入未学概念。\n"
        "3. 只输出一个合法 JSON 对象，字段固定为：\n"
        '{"title","mood","musical_scenario","goal","time_sig","bpm","rhythm_focus","texture","dynamics_plan","task_type","practice_steps":[],"self_check_focus":[]}'
    )
    user_prompt = (
        f"{context}\n"
        f"建议任务类型：{task_type}（可选：{', '.join(MUSIC_TASK_TYPES)}）\n"
        f"允许拍号：{', '.join(allowed.get('time_sigs') or rule.get('time_sigs') or ['4/4'])}\n"
        f"允许 BPM 范围：{allowed.get('bpm') or rule.get('bpm') or [60, 72]}\n"
        f"允许织体：{', '.join(rule.get('textures') or ['single_rh'])}\n"
        f"是否允许力度记号：{'是（仅限 p/mp/mf/f/cresc./dim.）' if rule.get('allow_dynamics') else '否（dynamics_plan 留空数组）'}\n"
        "请生成一份贴近本单元目标、富有画面感的练习设计单 JSON。"
    )
    return system_prompt, user_prompt


def generate_music_practice_local(
    unit_id: str,
    *,
    practice_mode: str = "similar",
    task_type: str = "auto",
    weak_tags: list[str] | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    """纯程序化兜底生成音乐练习 session（保证无需联网/无 AI 也能零错误运行）。"""
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)
    spec = get_unit_practice_spec("music", uid)
    resolved_task = _normalize_task_type(task_type, uid, pm)
    used_seed = _resolve_seed(seed)
    brief = sanitize_music_design_brief({"task_type": resolved_task}, spec)
    return _assemble_music_session(
        spec,
        brief,
        source="procedural",
        practice_mode=pm,
        task_type=brief["task_type"],
        weak_tags=weak_tags,
        seed=used_seed,
    )


def generate_music_practice_with_ai(
    profile: dict[str, Any] | None,
    unit_id: str,
    *,
    practice_mode: str = "similar",
    task_type: str = "auto",
    weak_tags: list[str] | None = None,
    avoid_titles: list[str] | None = None,
    seed: int | None = None,
    chat_fn: Any = None,
) -> dict[str, Any]:
    """混合生成管线：AI 输出设计单 JSON -> 参数白名单钳制 -> 程序化合成 -> 硬校验兜底。"""
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)
    spec = get_unit_practice_spec("music", uid)
    resolved_task = _normalize_task_type(task_type, uid, pm)
    used_seed = _resolve_seed(seed)

    if not profile and chat_fn is None:
        return generate_music_practice_local(
            uid,
            practice_mode=pm,
            task_type=resolved_task,
            weak_tags=weak_tags,
            seed=used_seed,
        )

    if chat_fn is None:
        try:
            from ai_assist import chat_messages as _chat

            chat_fn = _chat
        except Exception as exc:
            session = generate_music_practice_local(
                uid,
                practice_mode=pm,
                task_type=resolved_task,
                weak_tags=weak_tags,
                seed=used_seed,
            )
            session["fallback_note"] = f"AI 服务不可用，已切换本地程序化生成：{exc}"
            return session

    system_prompt, user_prompt = _build_music_design_prompts(
        spec,
        pm,
        resolved_task,
        weak_tags=weak_tags,
        avoid_titles=avoid_titles,
    )
    try:
        raw_reply = _call_music_design_ai(chat_fn, profile, system_prompt, user_prompt)
        parsed = _extract_json_obj(raw_reply)
        if not isinstance(parsed, dict):
            raise ValueError("模型未返回有效 JSON 设计单")
    except Exception as exc:
        session = generate_music_practice_local(
            uid,
            practice_mode=pm,
            task_type=resolved_task,
            weak_tags=weak_tags,
            seed=used_seed,
        )
        session["fallback_note"] = f"AI 设计单解析失败，已回退本地程序化生成：{exc}"
        return session

    brief = sanitize_music_design_brief(parsed, spec)
    return _assemble_music_session(
        spec,
        brief,
        source="hybrid",
        practice_mode=pm,
        task_type=brief["task_type"],
        weak_tags=weak_tags,
        seed=used_seed,
    )
