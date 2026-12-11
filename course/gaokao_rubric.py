# -*- coding: utf-8 -*-
"""高考双轴标尺（难度 / 创新度）：将 0–100 数值映射为新高考真题题位与情境创新标准，供 AI 命题严格对齐。"""

from __future__ import annotations


DEFAULT_DIFFICULTY_TARGET = 25
DEFAULT_NOVELTY_TARGET = 20


EXERCISE_JSON_RULE = ("Return exactly one JSON object with stem, answer, and solution. "
    "For visual questions, diagram_spec and diagram_svg are optional. "
    "Do not include markdown fences or text outside the JSON object."
)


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
        cur_d = min(95, cur_d + 6)
        cur_n = min(90, cur_n + 5)
    elif is_correct is False:
        cur_d = max(15, cur_d - 4)
        cur_n = max(10, cur_n - 3)
    if difficulty is not None:
        cur_d = max(0, min(100, int(difficulty)))
    if novelty is not None:
        cur_n = max(0, min(100, int(novelty)))
    mt[mid] = {"difficulty_target": cur_d, "novelty_target": cur_n}
    return cur_d, cur_n


def difficulty_band(diff: int) -> tuple[str, str]:
    """将难度值（0–100）映射为新高考真题题位与能力要求。"""
    d = max(0, min(100, int(diff)))
    if d <= 25:
        return (
            "课本基础 / 送分题位（0–25）",
            "对标选择前 4 题、填空第 1 题或大题第 (1) 问；单知识点直接应用必背概念/公式/规律，条件直给、计算极简、无隐含陷阱。",
        )
    if d <= 45:
        return (
            "基础巩固 / 中低档题位（26–45）",
            "对标选择第 5–6 题或常规大题前两问；2 个基础知识点串联，标准课内模型，计算量小，侧重熟悉通法。",
        )
    if d <= 65:
        return (
            "中档主力 / 标准大题位（46–65）",
            "对标选择第 7 题、多选前 2 题或解答题中档主力题；需完整解题模型与规范步骤，包含 1 个高频易错点或边界条件。",
        )
    if d <= 80:
        return (
            "选填压轴 / 解答次压轴位（66–80）",
            "对标单选第 8 题、多选/填空压轴或解答题倒数第 2 题；多模块综合、含隐含条件、临界状态或分类讨论，区分度明显。",
        )
    return (
        "全卷压轴 / 高阶选拔位（81–100）",
        "对标全卷最后 1 题压轴问（如导数/圆锥曲线/电磁复合场/多重平衡/科研探究压轴）；需高阶构造、深度建模或严密逻辑论证。",
    )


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


def pick_next_basic_item(items: list[dict], coverage: dict[str, int] | None) -> tuple[str, str, int, int]:
    """基础模式轮转选点：优先选覆盖次数最少（未练过优先）的基础知识/技巧条目，避免随机出题不均。"""
    cov = coverage if isinstance(coverage, dict) else {}
    valid = [it for it in (items or []) if isinstance(it, dict) and (it.get("id") or it.get("title") or it.get("name"))]
    if not valid:
        return "", "", 0, 0
    scored = []
    for idx, it in enumerate(valid):
        iid = str(it.get("id") or f"item_{idx}")
        cnt = int(cov.get(iid, 0) or 0)
        scored.append((cnt, idx, iid, it))
    scored.sort(key=lambda x: (x[0], x[1]))
    _, _, best_id, best_it = scored[0]
    text = str(best_it.get("summary") or best_it.get("title") or best_it.get("name") or "").strip()
    covered_cnt = sum(1 for _, _, iid, _ in scored if int(cov.get(iid, 0) or 0) > 0)
    return best_id, text, covered_cnt, len(valid)


def format_dedup_hint(recent_stems: list[str] | None) -> str:
    """将近期已出过的题干摘要注入命题提示词，避免连续生成重复或雷同题目。"""
    cleaned = [str(s or "").strip().replace("\n", " ")[:90] for s in (recent_stems or []) if str(s or "").strip()]
    if not cleaned:
        return ""
    lines = "\n".join(f"- {s}" for s in cleaned[-6:])
    return (
        "\n【防重复约束】以下为本模块近期已生成过的题目摘要，请更换题型、情境、数值或考查角度，严禁重复或仅微调数字：\n"
        + lines
    )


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
        repaired = re.sub(
            r'\\(?!(?:["\\/]|u[0-9a-fA-F]{4})|[bfnrt](?![a-zA-Z]))',
            r'\\\\', raw,
        )
        try:
            parsed_raw = json.loads(raw)
        except (TypeError, ValueError):
            parsed_raw = None
        if isinstance(parsed_raw, dict):
            if any(ord(char) in (8, 9, 12, 13) for value in parsed_raw.values()
                   if isinstance(value, str) for char in value):
                try:
                    parsed_repaired = json.loads(repaired)
                except (TypeError, ValueError):
                    parsed_repaired = None
                if isinstance(parsed_repaired, dict):
                    return parsed_repaired
            return parsed_raw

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
        cleaned_raw = ''.join(cleaned)
        candidates = [repaired, cleaned_raw]
        for candidate in candidates:
            try:
                result = json.loads(candidate)
            except (TypeError, ValueError):
                continue
            if isinstance(result, dict):
                return result
    return None


def exercise_answer(payload: dict) -> str:
    """将新旧题目 JSON 的答案字段归一为文本。"""
    if not isinstance(payload, dict):
        return ''
    answer = payload.get('answer') or payload.get('expected_answer') or ''
    return str(answer).strip()
