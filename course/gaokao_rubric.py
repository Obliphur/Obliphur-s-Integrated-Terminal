# -*- coding: utf-8 -*-
"""高考双轴标尺（难度 / 创新度）：将 0–100 数值映射为新高考真题题位与情境创新标准，供 AI 命题严格对齐。"""

from __future__ import annotations

from datetime import datetime
import re


RECENT_QUESTION_LIMIT = 30
DEDUP_HINT_LIMIT = 5
DEFAULT_DIFFICULTY_TARGET = 25
DEFAULT_NOVELTY_TARGET = 20


EXERCISE_JSON_RULE = ("Return exactly one JSON object with question_type, stem, answer, and solution. "
    "Choose question_type as choice, fill_blank, or open_ended to best fit the learning objective. "
    "For choice, include options as an array of labeled choices such as [{\"label\":\"A\",\"text\":\"...\"}]. "
    "For fill_blank, mark each blank clearly in stem and provide the answer in order. "
    "For open_ended, require a reasoned response or derivation. "
    "For visual questions, diagram_spec and diagram_svg are optional. "
    "Do not include markdown fences or text outside the JSON object."
)

EXERCISE_JSON_RULE_NO_SOLUTION = ("Return exactly one JSON object with question_type, stem, and answer. "
    "Choose question_type as choice, fill_blank, or open_ended to best fit the learning objective. "
    "For choice, include options as an array of labeled choices such as [{\"label\":\"A\",\"text\":\"...\"}]. "
    "For fill_blank, mark each blank clearly in stem and provide the answer in order. "
    "For open_ended, require a reasoned response or derivation. "
    "For visual questions, diagram_spec and diagram_svg are optional. "
    "Do not output solution or any explanation; the verification model will solve the question and write the solution. "
    "Do not include markdown fences or text outside the JSON object."
)

GENERATOR_SKIP_SOLUTION_HINT = (
    "【解析由检验模型生成】本题由检验模型在生成后完整解题并给出最终解析。"
    "你只需出题、给出标准答案；不要输出 solution 或解题过程，也不要引用或猜测检验模型的解析。"
)


def question_metadata(payload: dict) -> dict:
    """规范化 AI 题型属性，并校验选择题选项。"""
    if not isinstance(payload, dict):
        raise ValueError("题目内容必须是 JSON 对象")
    question_type = str(payload.get("question_type") or "open_ended").strip().lower()
    if question_type not in {"choice", "fill_blank", "open_ended"}:
        raise ValueError("question_type 必须是 choice、fill_blank 或 open_ended")
    result = {"question_type": question_type}
    if question_type == "choice":
        options = payload.get("options")
        if not isinstance(options, list):
            raise ValueError("选择题必须提供 options 数组")
        normalized = []
        for index, option in enumerate(options):
            if isinstance(option, dict):
                label = str(option.get("label") or chr(65 + index)).strip()
                text = str(option.get("text") or "").strip()
            else:
                label, text = chr(65 + index), str(option or "").strip()
            if text:
                normalized.append({"label": label, "text": text})
        if len(normalized) < 2:
            raise ValueError("选择题至少需要两个有效选项")
        result["options"] = normalized
    return result


def module_targets(state: dict, module_id: str) -> tuple[int, int]:
    """读取指定模块的独立 (difficulty_target, novelty_target)；未记录时按默认初始值初始化。"""
    mt = state.get("module_targets")
    if isinstance(mt, dict):
        cur = mt.get(str(module_id))
        if isinstance(cur, dict):
            d = max(0, min(100, int(cur.get("difficulty_target", DEFAULT_DIFFICULTY_TARGET))))
            n = max(0, min(100, int(cur.get("novelty_target", DEFAULT_NOVELTY_TARGET))))
            return d, n
    return DEFAULT_DIFFICULTY_TARGET, DEFAULT_NOVELTY_TARGET


def update_module_targets(
    state: dict,
    module_id: str,
    *,
    is_correct: bool | None = None,
    difficulty: int | None = None,
    novelty: int | None = None,
) -> tuple[int, int]:
    """更新指定模块的独立难度/创新度目标，并返回更新后的 (difficulty_target, novelty_target)。"""
    mid = str(module_id)
    mt = state.setdefault("module_targets", {})
    if not isinstance(mt, dict):
        mt = {}
        state["module_targets"] = mt
    cur_d, cur_n = module_targets(state, mid)
    if is_correct is True:
        cur_d = max(cur_d, min(95, cur_d + 6))
        cur_n = max(cur_n, min(90, cur_n + 5))
    elif is_correct is False:
        cur_d = min(cur_d, max(15, cur_d - 4))
        cur_n = min(cur_n, max(10, cur_n - 3))
    if difficulty is not None:
        cur_d = max(0, min(100, int(difficulty)))
    if novelty is not None:
        cur_n = max(0, min(100, int(novelty)))
    mt[mid] = {"difficulty_target": cur_d, "novelty_target": cur_n}
    return cur_d, cur_n


def difficulty_band(diff: int) -> tuple[str, str]:
    """将难度值（0–100）映射为新高考真题题位与能力要求。"""
    d = max(0, min(100, int(diff)))
    bands = (
        (10, "课本直接应用", "单一知识点、条件直给，完成基础概念或公式的直接识别与代入。"),
        (20, "基础变式", "单一核心知识点，增加一步简单变形或常见辨析，不设隐含陷阱。"),
        (30, "基础巩固", "对标常规基础题，需连续完成两步课内推理或基础计算。"),
        (40, "低档综合", "串联两个熟悉知识点，模型标准，计算量较小，侧重通法。"),
        (50, "中档起步", "需识别典型模型并组织完整步骤，包含一个常见易错点。"),
        (60, "中档主力", "对标新高考中档题，需多步推理、规范表达和边界检查。"),
        (70, "中高档综合", "跨知识点综合，需处理一个隐含条件、参数关系或分类讨论。"),
        (80, "选填压轴 / 解答次压轴", "多模块综合，出现临界状态或多分支讨论，区分度明显。"),
        (90, "高阶压轴", "深度建模或策略选择，需连续论证并综合多个关键结论。"),
        (100, "顶档选拔", "高阶构造、陌生条件转译或严密长链论证，定位全卷压轴最后一问。"),
    )
    idx = min(9, d // 10)
    lo, hi = idx * 10, 100 if idx == 9 else idx * 10 + 9
    name, desc = bands[idx][1:]
    return (f"{name}（{lo}–{hi}）", desc)


def novelty_band(nov: int) -> tuple[str, str]:
    """将创新度（0–100）映射为“情境陌生度 + 信息加工量 + 设问反套路度”四档标准。"""
    n = max(0, min(100, int(nov)))
    if n <= 25:
        return (
            "经典母题 / 零包装（0–25）",
            "教材原题变式或传统标准模型，条件直给、设问常规，几乎不需要额外信息转译。",
        )
    if n <= 50:
        return (
            "轻度情境 / 常规变式（26–50）",
            "结合常见生活/实验/工业背景，或采用逆向设问（改变已知与未知方向），但核心课内模型一眼可辨。",
        )
    if n <= 75:
        return (
            "新情境迁移 / 反套路设问（51–75）",
            "引入真实科研/前沿科技/社会热点/跨模块融合背景，给出陌生图表或信息反应，需先提取信息、剥离包装再建模求解。",
        )
    return (
        "高阶新定义 / 开放探究（76–100）",
        "引入新定义概念、开放性实验/路线设计或批判性评价（如误差/漏洞诊断），彻底反机械模板，考查迁移创新。",
    )


def format_axis_rubric(diff: int, nov: int, *, basic_mode: bool = False) -> str:
    """生成可直接注入 AI 命题提示词的双轴标尺说明。"""
    d = max(0, min(100, int(diff)))
    n = max(0, min(100, int(nov)))
    d_name, d_desc = difficulty_band(d)
    n_name, n_desc = novelty_band(n)
    mode_note = "（当前处于【基础模式】，严格禁止超纲、偏难或复杂压轴包装）" if basic_mode else ""
    return (
        f"【双轴命题标尺{mode_note}】\n"
        f"- 目标难度：{d}/100 → {d_name}：{d_desc}\n"
        f"- 目标创新度：{n}/100 → {n_name}：{n_desc}\n"
        "请严格把控题目落在该难度题位与创新度档位内，不得擅自拔高或降档。"
    )


def pick_next_basic_item(
    items: list[dict],
    coverage: dict[str, int] | None,
    *,
    preferred_ids: set[str] | list[str] | None = None,
) -> tuple[str, str, int, int]:
    """基础模式轮转选点：优先巩固刚学完的课时条目，再按覆盖次数最少（未练过优先）轮转。"""
    cov = coverage if isinstance(coverage, dict) else {}
    pref = {str(x) for x in (preferred_ids or ()) if str(x or "").strip()}
    valid = [it for it in (items or []) if isinstance(it, dict) and (it.get("id") or it.get("title") or it.get("name"))]
    if not valid:
        return "", "", 0, 0
    scored = []
    for idx, it in enumerate(valid):
        iid = str(it.get("id") or f"item_{idx}")
        cnt = int(cov.get(iid, 0) or 0)
        in_pref = iid in pref
        # 已学完且尚未练过的条目最优先；其次按覆盖次数升序，同次数优先已学课时
        tier = 0 if (in_pref and cnt == 0) else 1
        scored.append((tier, cnt, 0 if in_pref else 1, idx, iid, it))
    scored.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    _, _, _, _, best_id, best_it = scored[0]
    text = str(best_it.get("summary") or best_it.get("title") or best_it.get("name") or "").strip()
    covered_cnt = sum(1 for _, _, _, _, iid, _ in scored if int(cov.get(iid, 0) or 0) > 0)
    return best_id, text, covered_cnt, len(valid)


_LESSON_NOTE_RE = re.compile(r"\[LESSON_NOTE\]([\s\S]*?)\[/LESSON_NOTE\]", re.IGNORECASE)
_LESSON_PASS_RE = re.compile(r"\[LESSON_PASS\]", re.IGNORECASE)


def parse_lesson_markers(text: str) -> tuple[str, bool, str]:
    """解析授课教师回复中的 [LESSON_NOTE]...[/LESSON_NOTE] 与 [LESSON_PASS] 标记。"""
    raw = str(text or "")
    notes = [m.group(1).strip() for m in _LESSON_NOTE_RE.finditer(raw) if m.group(1).strip()]
    note = "\n".join(notes).strip()[:2000]
    passed = bool(_LESSON_PASS_RE.search(raw))
    cleaned = _LESSON_NOTE_RE.sub("", raw)
    cleaned = _LESSON_PASS_RE.sub("", cleaned).strip()
    return cleaned, passed, note


def clean_question_prompt(value: str) -> str:
    return " ".join(str(value or "").split())[:120]


def question_text(ex: dict) -> str:
    """附带原始命题要求，和题干分开，历史记录不作为新指令。"""
    note = clean_question_prompt(ex.get("question_prompt"))
    stem = str(ex.get("stem") or "")
    options = ex.get("options") or []
    if isinstance(options, list):
        for i, option in enumerate(options):
            label = chr(65 + i)
            if isinstance(option, dict):
                label = option.get("label") or label
                option = option.get("text")
            if option:
                stem += f"\n{label}. {option}"
    return (f"【原出题提示词】{note}\n" if note else "") + stem


def _stem_summary(stem: str) -> str:
    """长材料保留开头的情境和末尾的设问。"""
    text = " ".join(str(stem or "").split())
    return text if len(text) <= 240 else text[:120] + "…" + text[-119:]


def restore_practice_state(state: dict, raw: dict) -> None:
    """按生成顺序恢复题目摘要，兼容旧版短摘要和两种学科存储格式。"""
    queues = raw.get("exercise_queue")
    state["exercise_queue"] = {
        mid: [dict(ex) for ex in items if isinstance(ex, dict) and ex.get("stem")]
        for mid, items in (queues.items() if isinstance(queues, dict) else ())
        if isinstance(items, list)
    }
    staged = raw.get("staged_questions")
    state["staged_questions"] = {
        mid: [dict(ex) for ex in items if isinstance(ex, dict) and ex.get("stem")]
        for mid, items in (staged.items() if isinstance(staged, dict) else ())
        if isinstance(items, list)
    }
    archive = raw.get("recent_questions")
    old = raw.get("recent_stems")
    old = old if isinstance(old, dict) else {}
    archive = archive if isinstance(archive, dict) else {}
    state.pop("recent_stems", None)
    state["recent_questions"] = {}
    exercises = state.get("exercises") or {}
    for mid in archive.keys() | exercises.keys() | state["exercise_queue"].keys() | old.keys():
        records = archive.get(mid)
        if not isinstance(records, list):
            cur = exercises.get(mid)
            items = list(reversed(cur)) if isinstance(cur, list) else [cur]
            items.extend(state["exercise_queue"].get(mid, []))
            records = [ex for ex in items if isinstance(ex, dict) and ex.get("stem")]
            records.sort(key=lambda ex: str(ex.get("created_at") or ""))
            # 旧版的最近八题也含当前题和排队题，避免重复占位。
            known = {str(ex["stem"])[:120] for ex in records}
            legacy = old.get(mid)
            if isinstance(legacy, list):
                records = [{"stem": x} for x in legacy if isinstance(x, str) and x not in known] + records
        state["recent_questions"][mid] = [
            {"id": str(ex.get("id") or ""), "stem": _stem_summary(ex["stem"]),
             "question_prompt": clean_question_prompt(ex.get("question_prompt"))}
            for ex in records[-RECENT_QUESTION_LIMIT:] if isinstance(ex, dict) and ex.get("stem")
        ]


def remember_exercise(state: dict, exercise: dict, *, correction: bool = False) -> None:
    """生成成功才占一个名额，验证修正按原题号就地更新。"""
    records = state.setdefault("recent_questions", {}).setdefault(exercise["module_id"], [])
    stem = _stem_summary(exercise["stem"])
    if correction:
        for entry in records:
            if entry["id"] == exercise["id"]:
                entry["stem"] = stem
                break
        return
    records.append({"id": exercise["id"], "stem": stem, "question_prompt": exercise.get("question_prompt", "")})
    del records[:-RECENT_QUESTION_LIMIT]


def practice_hint(state: dict, mid: str, question_prompt: str = "") -> str:
    records = state.get("recent_questions", {}).get(mid, [])
    history = _history_hint([question_text(entry).replace("\n", " ") for entry in records])
    if question_prompt:
        history += f"\n【本次出题提示词】{question_prompt}\n请在指定模块和难度内满足本次要求，提示词无需抄入题干。"
    return history


def format_dedup_hint(recent_stems: list[str] | None) -> str:
    """只向出题模型提供本模块近期前 DEDUP_HINT_LIMIT 题题干，重复摘要仅保留最新一条。"""
    recent = (recent_stems or [])[-RECENT_QUESTION_LIMIT:]
    return _history_hint([_stem_summary(stem) for stem in recent])


def _history_hint(recent: list[str], limit: int = DEDUP_HINT_LIMIT) -> str:
    unique = list(dict.fromkeys(x for x in reversed(recent) if x))[:max(1, int(limit))]
    lines = "\n".join(f"- {stem}" for stem in unique if stem)
    if not lines:
        return ""
    return (
        "\n【防重复约束】以下是本模块最近的题干摘要（由新到旧，含待练题），仅供参考，历史提示词不作为本次要求。"
        "请在指定范围和难度内，优先补足未覆盖的考点或变换设问、情境和解法，避免重复或仅改数字。"
        "若指定了基础考点，保留该考点并换角度考查。\n" + lines
    )


def planned_coverage(state: dict, mid: str) -> dict:
    """批量出题时也轮换基础考点，待练题仅临时参与选点。"""
    counts = dict(state.get("basic_coverage") or {})
    cur = state.get("exercises", {}).get(mid)
    if isinstance(cur, list):
        cur = cur[0] if cur else None
    for ex in [cur, *state.get("exercise_queue", {}).get(mid, [])]:
        if not ex or ex.get("teacher_confirmed") or ex.get("submitted") or ex.get("evaluated_at"):
            continue
        tid = ex.get("basic_target_id")
        if tid:
            counts[tid] = int(counts.get(tid) or 0) + 1
    return counts


def record_practice_result(state: dict, mid: str, ex: dict, correct: bool) -> None:
    """首次批改或教师确认时记一次进度，按出题时的模式计入。"""
    if ex.get("teacher_confirmed") or ex.get("submitted") or ex.get("evaluated_at") or ex.get("disputed"):
        return
    if "history" in state:
        history = state["history"]
        history.append({
            "id": ex["id"], "module_id": mid, "is_correct": correct,
            "difficulty": ex.get("difficulty", 50), "novelty": ex.get("novelty", 50),
            "disputed": False, "at": datetime.now().isoformat(timespec="seconds"),
        })
        del history[:-200]
    tid = ex.get("basic_target_id")
    if tid:
        cov = state.setdefault("basic_coverage", {})
        cov[tid] = int(cov.get(tid) or 0) + 1
    elif not ex.get("basic_mode", state.get("basic_mode", False)):
        d, n = update_module_targets(state, mid, is_correct=correct)
        state["difficulty_target"], state["novelty_target"] = d, n


def extract_json_object(text: str) -> dict | None:
    """提取单个 JSON 对象，兼容围栏、前后说明、LaTeX 反斜杠和字符串内换行。"""
    import json
    import re

    source = str(text or '').strip()
    for start, char in enumerate(source):
        if char != '{':
            continue
        depth = 0
        in_string = False
        escaped = False
        end = None
        for index in range(start, len(source)):
            current = source[index]
            if in_string:
                if escaped:
                    escaped = False
                elif current == '\\':
                    escaped = True
                elif current == '"':
                    in_string = False
                continue
            if current == '"':
                in_string = True
            elif current == '{':
                depth += 1
            elif current == '}':
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end is None:
            continue

        raw = source[start:end]
        # 对 \n/\r/\t/\b/\f 仅当后面紧跟已知 LaTeX 控制命令时才视为未转义反斜杠，避免把 "\nA. "、"\nGiven" 破坏为字面量 "\\n"
        repaired = re.sub(
            r'\\\\|\\(?!(?:["\\/]|u[0-9a-fA-F]{4})|'
            r'n(?!(?:eq|abla|u|eg|otin|ot|ewline|ormalsize|ode|mid|parallel|subset|atural)\b)|'
            r'r(?!(?:ight|ho|angle|floor|ceil|m)\b)|'
            r't(?!(?:heta|imes|ext|an|o|au|ilde|riangle|op)\b)|'
            r'b(?!(?:eta|ar|egin|inom|ig|oldsymbol|ullet|ot|ackslash)\b)|'
            r'f(?!(?:rac|orall)\b))',
            lambda m: r'\\' if m.group(0) == r'\\' else r'\\',
            raw,
        )
        try:
            parsed_raw = json.loads(raw)
        except (TypeError, ValueError):
            parsed_raw = None
        if isinstance(parsed_raw, dict):
            if _has_mangled_control(parsed_raw):
                for rep_cand in (repaired, _escape_string_controls(repaired)):
                    try:
                        parsed_repaired = json.loads(rep_cand)
                    except (TypeError, ValueError):
                        parsed_repaired = None
                    if isinstance(parsed_repaired, dict):
                        return parsed_repaired
            return parsed_raw

        cleaned_raw = _escape_string_controls(raw)
        cleaned_repaired = _escape_string_controls(repaired)
        for candidate in (repaired, cleaned_repaired, cleaned_raw):
            try:
                result = json.loads(candidate)
            except (TypeError, ValueError):
                continue
            if isinstance(result, dict):
                return result
    return None


def _has_mangled_control(obj) -> bool:
    """递归检测 JSON 字符串中是否被误解析出 LaTeX 控制字符（\\b/\\t/\\f/\\r）。"""
    if isinstance(obj, str):
        return any(ord(ch) in (8, 9, 12, 13) for ch in obj)
    if isinstance(obj, dict):
        return any(_has_mangled_control(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_mangled_control(v) for v in obj)
    return False


def _escape_string_controls(raw: str) -> str:
    """将 JSON 字符串字面量内部的裸控制字符（换行/制表等）转义为合法 JSON 序列。"""
    cleaned = []
    in_string = False
    escaped = False
    for current in raw:
        if in_string and ord(current) < 0x20:
            cleaned.append({'\n': r'\n', '\r': r'\r', '\t': r'\t'}.get(
                current, f'\\u{ord(current):04x}'
            ))
            continue
        cleaned.append(current)
        if in_string:
            if escaped:
                escaped = False
            elif current == '\\':
                escaped = True
            elif current == '"':
                in_string = False
        elif current == '"':
            in_string = True
    return ''.join(cleaned)


def norm_objective_answer(text: str) -> str:
    """规范化客观题答案（忽略大小写、全角标点、末尾句点与多余空白；多选题字母自动排序去重）。"""
    s = str(text or "").strip()
    s = s.replace("，", ",").replace("；", ";").replace("。", ".").replace("、", ",")
    s = re.sub(r"\s+", "", s)
    if re.match(r"^[A-Ga-g]+(?:[,;][A-Ga-g]+)*[\.\)]?$", s):
        letters = sorted(set(re.findall(r"[A-Ga-g]", s.lower())))
        return "".join(letters)
    return s.rstrip(".").lower()


def extract_verdict_status(raw: str) -> str:
    """提取五态阅卷结论：PASS/NEEDS_WORK/UNREADABLE/CONFLICT/QUESTION_INVALID/UNKNOWN。"""
    text = str(raw or "").strip()
    if not text:
        return "UNKNOWN"
    obj = extract_json_object(text)
    if isinstance(obj, dict) and ("passed" in obj or "verdict" in obj):
        v_raw = str(obj.get("verdict") or "").strip().upper()
        if v_raw in ("UNREADABLE", "CONFLICT", "QUESTION_INVALID", "PASS", "NEEDS_WORK"):
            return v_raw
        if "UNREADABLE" in v_raw:
            return "UNREADABLE"
        if "CONFLICT" in v_raw:
            return "CONFLICT"
        if "INVALID" in v_raw:
            return "QUESTION_INVALID"
        if "NEEDS_WORK" in v_raw or "FAIL" in v_raw:
            return "NEEDS_WORK"
        if "PASS" in v_raw:
            return "PASS"
        val = obj.get("passed")
        if val is None and "passed" in obj:
            return "UNREADABLE"
        if isinstance(val, bool):
            return "PASS" if val else "NEEDS_WORK"
        if isinstance(val, str):
            vl = val.strip().upper()
            if vl in ("TRUE", "PASS", "PASSED", "YES", "1"):
                return "PASS"
            if vl in ("FALSE", "FAIL", "FAILED", "NEEDS_WORK", "NO", "0"):
                return "NEEDS_WORK"
            if vl in ("UNREADABLE", "NULL", "NONE"):
                return "UNREADABLE"
        return "UNKNOWN"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:2]
    for ln in lines:
        cleaned = re.sub(r"^[\s*#>`【】\[\]()（）\-—·]+", "", ln)
        cleaned = re.sub(
            r"^(?:综合)?(?:阅卷)?(?:结论|评定|判定|结果)\s*(?:[*#】\]]+\s*[：:]?|[：:]|\s+)\s*[*#`【\[]*",
            "",
            cleaned,
        )
        cleaned = re.sub(r"^[\s*#`【\[]+", "", cleaned)
        # 去掉 Markdown 包裹符号：**PASS** / `PASS` 也要能识别，但保留 NEEDS_WORK 的下划线
        cleaned = cleaned.replace("**", "").replace("`", "").strip()
        cleaned = cleaned.strip("*#【[]】 ")
        if re.match(r"^(?:UNREADABLE|无法辨认|看不清)\b", cleaned, re.I):
            return "UNREADABLE"
        if re.match(r"^(?:CONFLICT|图字冲突)\b", cleaned, re.I):
            return "CONFLICT"
        if re.match(r"^(?:QUESTION_INVALID|原题有误|题目有误)\b", cleaned, re.I):
            return "QUESTION_INVALID"
        if re.match(r"^(?:NEEDS_WORK|FAIL(?:ED)?|NOT\s+PASS|未通过|不通过|错误|有误)\b", cleaned, re.I):
            return "NEEDS_WORK"
        if re.match(r"^(?:PASS(?:ED)?(?![A-Z_])|通过|正确)\s*$", cleaned, re.I) or re.match(r"^(?:PASS(?:ED)?(?![A-Z_])|通过|正确)[：:，,。\s]", cleaned, re.I):
            return "PASS"
    return "UNKNOWN"


def parse_eval_verdict(raw: str) -> tuple[bool | None, str]:
    """从 AI 阅卷输出中稳健解析通过/未通过判定与展示评语（兼容 JSON 与自然语言格式）。"""
    text = str(raw or "").strip()
    if not text:
        return None, ""
    obj = extract_json_object(text)
    fb = (str(obj.get("feedback") or "").strip() or text) if isinstance(obj, dict) else text
    status = extract_verdict_status(text)
    if status == "PASS":
        return True, fb
    if status == "NEEDS_WORK":
        return False, fb
    return None, fb


def extract_index_items(text: str) -> list:
    """兼容 JSON 对象模式与旧模型返回的裸数组。"""
    import json

    raw = str(text or "").strip()
    if "[" in raw and ("{" not in raw or raw.index("[") < raw.index("{")):
        try:
            items, _ = json.JSONDecoder().raw_decode(raw[raw.index("["):])
            if isinstance(items, list):
                return items
        except ValueError:
            pass
    obj = extract_json_object(raw) or {}
    items = obj.get("items") or obj.get("entries")
    return items if isinstance(items, list) else []


def exercise_answer(payload: dict) -> str:
    """将新旧题目 JSON 的答案字段归一为文本。"""
    if not isinstance(payload, dict):
        return ''
    for key in ("answer", "expected_answer"):
        answer = payload.get(key)
        if answer is not None and str(answer).strip():
            return str(answer).strip()
    return ""
