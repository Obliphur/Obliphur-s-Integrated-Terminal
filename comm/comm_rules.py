# -*- coding: utf-8 -*-
"""人设文件中的声明式条件；只解析数据，不执行文件中的代码。"""

import math
import re

import config


def rule_lines(text, section):
    """区块必须完整且唯一；空行与 # 注释不参与判定。"""
    start, end = f"[{section}]", f"[/{section}]"
    lines = text.replace("\r\n", "\n").splitlines()
    heads = [i for i, line in enumerate(lines) if line.strip().lower() == start]
    tails = [i for i, line in enumerate(lines) if line.strip().lower() == end]
    if len(heads) != 1 or len(tails) != 1 or heads[0] >= tails[0]:
        return []
    return [line.strip() for line in lines[heads[0] + 1:tails[0]]
            if line.strip() and not line.lstrip().startswith("#")]


def tension_rules(text):
    """条件名与参考基础增量由人设指定；X 不设参考值，由模型判断。"""
    out = {}
    for line in rule_lines(text, "tension"):
        m = re.fullmatch(r"([a-z_]{1,32})\s*[:：]\s*\[(\d{1,3}|X)\]\s*(\S.*)", line)
        if not m or m[1] in out:
            return {}
        gain = None if m[2] == "X" else int(m[2])
        if gain is not None and not 1 <= gain <= config.COMM_TENSION_GAIN_MAX:
            return {}
        out[m[1]] = (gain, m[3])
    return out


def valence_rules(text):
    """情绪效价条件由人设声明；参考值带符号，X 表示不定量。"""
    out = {}
    for line in rule_lines(text, "valence"):
        m = re.fullmatch(r"([a-z_]{1,32})\s*[:：]\s*\[([+-]?\d{1,3}|X)\]\s*(\S.*)", line)
        if not m or m[1] in out:
            return {}
        shift = None if m[2] == "X" else int(m[2])
        if shift is not None and (shift == 0 or abs(shift) > 40):
            return {}
        out[m[1]] = (shift, m[3])
    return out


def valence_initial(text):
    """读取人设的初始效价；缺省或格式错误时回到 0。"""
    lines = rule_lines(text, "valence:initial")
    if len(lines) != 1:
        return 0.0
    match = re.fullmatch(r"initial\s*[:：]\s*([+-]?\d+(?:\.\d+)?)", lines[0])
    if not match:
        return 0.0
    value = float(match[1])
    return value if math.isfinite(value) and -100.0 <= value <= 100.0 else 0.0


def valence_event(text, event):
    """真实联合行动完成奖励；缺省或格式错误时不加值。"""
    out = {}
    for line in rule_lines(text, "valence:events"):
        match = re.fullmatch(r"(joint_completed)\s*[:：]\s*([+]?\d{1,3})", line)
        if not match or match[1] in out or not 0 <= int(match[2]) <= 100:
            return 0
        out[match[1]] = int(match[2])
    return out.get(event, 0)


def valence_burst_rules(text):
    """读取可选爆发联动参数；格式错误时使用中性默认值。"""
    lines = rule_lines(text, "valence:burst")
    if not lines:
        return {"burst_rate": 1.0, "burst_end_shift": 0}
    out = {"burst_rate": 1.0, "burst_end_shift": 0}
    seen = set()
    for line in lines:
        pair = re.fullmatch(r"(burst_rate|burst_end_shift)\s*[:：]\s*([+-]?\d+(?:\.\d+)?)", line)
        if not pair or pair[1] in seen:
            return {"burst_rate": 1.0, "burst_end_shift": 0}
        seen.add(pair[1])
        number = float(pair[2])
        if not math.isfinite(number):
            return {"burst_rate": 1.0, "burst_end_shift": 0}
        if pair[1] == "burst_rate":
            if not 0.0 <= number <= 5.0:
                return {"burst_rate": 1.0, "burst_end_shift": 0}
            out[pair[1]] = number
        else:
            if not number.is_integer() or abs(number) > 100:
                return {"burst_rate": 1.0, "burst_end_shift": 0}
            out[pair[1]] = int(number)
    return out


def scenario_rules(text):
    """读取情景模拟效价阈值；未声明或格式错误时返回 None。"""
    entries = rule_lines(text, "scenario")
    if not entries:
        return None
    out = {}
    for line in entries:
        pair = re.fullmatch(r"(propose_valence|ignore_valence)\s*[:：]\s*([+-]?\d+(?:\.\d+)?)", line)
        if not pair or pair[1] in out:
            return None
        value = float(pair[2])
        if not math.isfinite(value) or not -100.0 <= value <= 100.0:
            return None
        out[pair[1]] = value
    if len(out) != 2 or out["ignore_valence"] > out["propose_valence"]:
        return None
    return out


def typing_delay_rules(text):
    """读取可选打字延迟参数；空缺或格式错误时返回 (None, None)。"""
    lines = rule_lines(text, "typing")
    if not lines:
        return None, None
    out = {}
    for line in lines:
        pair = re.fullmatch(r"(char|cjk)\s*[:：]\s*(\d+(?:\.\d+)?)", line)
        if not pair or pair[1] in out:
            return None, None
        value = float(pair[2])
        if not math.isfinite(value) or not 0.0 <= value <= 5.0:
            return None, None
        out[pair[1]] = value
    return out.get("char"), out.get("cjk")


def shift_range(text):
    """可选平移区块：缺省允许全天，格式错误返回 None；起点大于终点表示跨午夜。"""
    if not re.search(r"^\s*\[/?shift\]\s*$", text, re.I | re.M):
        return 0, 1439
    lines = rule_lines(text, "shift")
    if len(lines) != 1:
        return None
    m = re.fullmatch(r"range\s*[:：]\s*\[\s*(\d{1,2})[:：](\d{2})\s*[,，]\s*(\d{1,2})[:：](\d{2})\s*\]", lines[0])
    if not m:
        return None
    h1, m1, h2, m2 = map(int, m.groups())
    return (h1 * 60 + m1, h2 * 60 + m2) if h1 < 24 and h2 < 24 and m1 < 60 and m2 < 60 else None


def shift_allows(bounds, minutes):
    """记录按合法时刻保存，新请求才应用当前人设的范围。"""
    if bounds is None or not 0 <= minutes < 1440:
        return False
    lo, hi = bounds
    return lo <= minutes <= hi if lo <= hi else minutes >= lo or minutes <= hi


def tension_event(text, event):
    """真实系统事件绑定到人设条件；未声明时不增长。"""
    rules = tension_rules(text)
    out = {}
    for line in rule_lines(text, "tension:events"):
        m = re.fullmatch(r"([a-z_]+)\s*[:：]\s*\[([a-z_]{1,32})\s*[,，]\s*(\d{1,3})\]", line)
        if not m or m[1] != "joint_hp_loss" or m[1] in out or m[2] not in rules or not 1 <= int(m[3]) <= config.COMM_TENSION_GAIN_MAX:
            return None
        out[m[1]] = (m[2], int(m[3]))
    return out.get(event)


def tension_relationship_rules(text):
    """亲密关系下的张力条件门控与增幅；格式为 条件名:[only,倍率] 或 条件名:[倍率]。"""
    rules = tension_rules(text)
    out = {}
    for line in rule_lines(text, "tension:relationship"):
        m = re.fullmatch(r"([a-z_]{1,32})\s*[:：]\s*\[\s*(?:(only)\s*[,，]\s*)?(\d+(?:\.\d+)?)\s*\]", line)
        if not m or m[1] not in rules or m[1] in out:
            return {}
        rate = float(m[3])
        if not math.isfinite(rate) or not 0.0 <= rate <= 5.0:
            return {}
        out[m[1]] = (bool(m[2]), rate)
    return out


def condition_rules(text, strict=False):
    """按日程的字段:数值/列表格式读取；支持删减条件，非法项使整组无效。"""
    out, enabled = {}, []
    fields = {"joint": ("joint_days", "joint_lv", "joint_n"),
              "study": ("study_days", "study_h", "idle_h"),
              "messages": ("msgs",), "today": ("today_h",),
              "contract_breaks": ("contract_breaks",), "sleep_range": ("sleep_range",),
              "short_focus": ("short_focus",), "idle_days": ("idle_days",)}
    for line in rule_lines(text, "condition:strict" if strict else "condition"):
        pair = re.split(r"[:：]", line, maxsplit=1)
        if len(pair) != 2:
            return None
        key, value = (s.strip() for s in pair)
        if key in enabled:
            return None
        enabled.append(key)
        if key == "period":
            if value != "special":
                return None
            continue
        if key == "courses":
            if value != "all":
                return None
            continue
        if key not in fields:
            return None
        # 多值字段必须使用与 routine 一致的方括号列表。
        if len(fields[key]) > 1 and not (value.startswith("[") and value.endswith("]")):
            return None
        try:
            values = [float(v.strip()) for v in value.strip("[]").replace("，", ",").split(",")]
        except ValueError:
            return None
        if len(values) != len(fields[key]) or any(not math.isfinite(v) or v < 0 for v in values):
            return None
        for name, v in zip(fields[key], values):
            if name in ("joint_days", "study_days") and not (1 <= v <= config.COMM_CONDITION_KEEP_DAYS and v.is_integer()):
                return None
            if name in ("joint_lv", "joint_n", "msgs", "contract_breaks", "short_focus", "idle_days") and (v > 2147483647 or not v.is_integer()):
                return None
            out[name] = int(v) if name not in ("study_h", "idle_h", "today_h", "sleep_range") else v
    return (out, enabled) if enabled else None


def _parse_iso_date(raw):
    """校验 YYYY-MM-DD 合法日期；非法返回 None。"""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(raw or "").strip())
    if not m:
        return None
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    if not (1900 <= y <= 2100):
        return None
    try:
        from datetime import date as _date
        _date(y, mo, d)
    except ValueError:
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"


def persona_clock_rules(text):
    """动态年龄与生日配置 [persona:clock]：birth:YYYY-MM-DD；缺省或非法返回 None。"""
    lines = rule_lines(text, "persona:clock")
    if not lines:
        return None
    out = {}
    for line in lines:
        pair = re.split(r"[:：]", line, maxsplit=1)
        if len(pair) != 2:
            return None
        key, raw = pair[0].strip().lower(), pair[1].strip()
        if key != "birth" or key in out:
            return None
        iso = _parse_iso_date(raw)
        if not iso:
            return None
        out["birth"] = iso
    return out if "birth" in out else None


def persona_milestones_rules(text):
    """单向人生里程碑 [persona:milestones]：stage_id:[YYYY-MM-DD] 标签 | 状态说明；非法项使整组无效。"""
    out = []
    seen = set()
    for line in rule_lines(text, "persona:milestones"):
        m = re.fullmatch(r"([a-z][a-z0-9_]{0,31})\s*[:：]\s*\[\s*(\d{4}-\d{2}-\d{2})\s*\]\s*(\S.*)", line)
        if not m or m[1] in seen:
            return []
        iso = _parse_iso_date(m[2])
        if not iso:
            return []
        parts = [p.strip() for p in m[3].split("|", 1)]
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return []
        seen.add(m[1])
        out.append({"id": m[1], "date": iso, "label": parts[0][:40], "summary": parts[1][:240]})
    out.sort(key=lambda item: (item["date"], item["id"]))
    return out


def life_arcs_specs(text):
    """角色慢变量生活线完整解析：支持可选阶段门控 (@before/@since/@stage) 与主题池自动轮换 (主题1;主题2 >> 阶段1 | 阶段2)。"""
    out = {}
    pat = re.compile(
        r"([a-z_]{1,32})(?:\(\s*@(before|since|stage)\s*[:：]\s*([a-z0-9_,\s]+)\s*\))?\s*[:：]\s*"
        r"\[\s*(\d{1,2})\s*[,，]\s*(\d{1,2})\s*\]\s*(\S.*)"
    )
    for line in rule_lines(text, "life:arcs"):
        m = pat.fullmatch(line)
        if not m or m[1] in out:
            return {}
        arc_id = m[1]
        when_mode = m[2] or ""
        when_stages = tuple(s.strip() for s in (m[3] or "").split(",") if s.strip()) if when_mode else ()
        if when_mode and (not when_stages or (when_mode in ("before", "since") and len(when_stages) != 1)):
            return {}
        lo, hi = int(m[4]), int(m[5])
        body = m[6].strip()
        topics = ()
        if ">>" in body:
            t_raw, s_raw = body.split(">>", 1)
            topics = tuple(t.strip() for t in re.split(r"[;；]", t_raw) if t.strip())
            if not (2 <= len(topics) <= 24):
                return {}
            body = s_raw.strip()
        stages = tuple(part.strip() for part in body.split("|") if part.strip())
        if not (1 <= lo <= hi <= 60) or not (2 <= len(stages) <= 12):
            return {}
        out[arc_id] = {
            "id": arc_id,
            "min_days": lo,
            "max_days": hi,
            "stages": stages,
            "topics": topics,
            "when_mode": when_mode,
            "when_stages": when_stages,
        }
    return out


def life_arcs_rules(text):
    """角色慢变量生活线兼容接口：返回 {arc_id: (min_days, max_days, stages)}；非法项使整组无效。"""
    return {
        arc_id: (spec["min_days"], spec["max_days"], spec["stages"])
        for arc_id, spec in life_arcs_specs(text).items()
    }


def partner_arc_rules(text):
    """非主人设伴侣弧线配置 [partner:arc]：包含伴侣称呼、单向关系阶段与伴侣生活线；缺省或非法返回 None。"""
    lines = rule_lines(text, "partner:arc")
    if not lines:
        return None
    name = ""
    stages = []
    seen_stages = set()
    arcs = {}
    stage_pat = re.compile(
        r"stage\s*[:：]\s*([a-z][a-z0-9_]{0,31})\s*[:：]\s*\[\s*(\d{1,3})\s*[,，]\s*(\d{1,3})\s*\]\s*(\S.*)"
    )
    arc_pat = re.compile(
        r"arc\s*[:：]\s*([a-z_]{1,32})(?:\(\s*@(before|since|stage)\s*[:：]\s*([a-z0-9_,\s]+)\s*\))?\s*[:：]\s*"
        r"\[\s*(\d{1,2})\s*[,，]\s*(\d{1,2})\s*\]\s*(\S.*)"
    )
    for line in lines:
        if re.match(r"name\s*[:：]", line):
            val = re.split(r"[:：]", line, maxsplit=1)[1].strip()
            if not val or len(val) > 32:
                return None
            name = val
            continue
        ms = stage_pat.fullmatch(line)
        if ms:
            sid = ms[1]
            lo, hi = int(ms[2]), int(ms[3])
            parts = [p.strip() for p in ms[4].split("|", 1)]
            if sid in seen_stages or not (1 <= lo <= hi <= 180) or len(parts) != 2 or not parts[0] or not parts[1]:
                return None
            seen_stages.add(sid)
            stages.append({
                "id": sid,
                "min_days": lo,
                "max_days": hi,
                "label": parts[0][:40],
                "summary": parts[1][:240],
            })
            continue
        ma = arc_pat.fullmatch(line)
        if ma:
            arc_id = ma[1]
            if arc_id in arcs:
                return None
            when_mode = ma[2] or ""
            when_stages = tuple(s.strip() for s in (ma[3] or "").split(",") if s.strip()) if when_mode else ()
            if when_mode and (not when_stages or (when_mode in ("before", "since") and len(when_stages) != 1)):
                return None
            lo, hi = int(ma[4]), int(ma[5])
            body = ma[6].strip()
            topics = ()
            if ">>" in body:
                t_raw, s_raw = body.split(">>", 1)
                topics = tuple(t.strip() for t in re.split(r"[;；]", t_raw) if t.strip())
                if not (2 <= len(topics) <= 24):
                    return None
                body = s_raw.strip()
            arc_stages = tuple(part.strip() for part in body.split("|") if part.strip())
            if not (1 <= lo <= hi <= 60) or not (2 <= len(arc_stages) <= 12):
                return None
            arcs[arc_id] = {
                "id": arc_id,
                "min_days": lo,
                "max_days": hi,
                "stages": arc_stages,
                "topics": topics,
                "when_mode": when_mode,
                "when_stages": when_stages,
            }
            continue
        return None
    if not stages and not arcs:
        return None
    return {"name": name, "stages": stages, "arcs": arcs}


def _int_section(text, section, bounds, defaults):
    """解析键值对整数区块；缺省返回 None，格式错误或重复键返回 None。"""
    lines = rule_lines(text, section)
    if not lines:
        return None
    out = dict(defaults)
    seen = set()
    for line in lines:
        pair = re.split(r"[:：]", line, maxsplit=1)
        if len(pair) != 2:
            return None
        key, raw = pair[0].strip(), pair[1].strip()
        if key not in bounds or key in seen:
            return None
        seen.add(key)
        if not re.fullmatch(r"\d{1,3}", raw):
            return None
        lo, hi = bounds[key]
        val = int(raw)
        if not (lo <= val <= hi):
            return None
        out[key] = val
    return out


def trend_rules(text):
    """跨周趋势洞察模板配置；缺省或非法返回 None。"""
    return _int_section(
        text, "trend",
        {"window": (3, 14), "min_days": (2, 14), "delta_pct": (5, 50)},
        {"window": 7, "min_days": 3, "delta_pct": 15},
    )


def callback_rules(text):
    """延迟回调模板配置；缺省或非法返回 None。"""
    return _int_section(
        text, "callback",
        {"lookahead_days": (0, 3), "expire_days": (1, 7), "max_due": (1, 5)},
        {"lookahead_days": 0, "expire_days": 2, "max_due": 2},
    )


def anti_repeat_rules(text):
    """防复读护栏模板配置；缺省或非法返回 None。"""
    lines = rule_lines(text, "anti_repeat")
    if not lines:
        return None
    bounds = {"window": (6, 30), "min_hits": (2, 6), "max_items": (2, 10)}
    out = {"window": 16, "min_hits": 3, "max_items": 6, "forbid": ()}
    seen = set()
    for line in lines:
        pair = re.split(r"[:：]", line, maxsplit=1)
        if len(pair) != 2:
            return None
        key, raw = pair[0].strip(), pair[1].strip()
        if key in seen:
            return None
        seen.add(key)
        if key == "forbid":
            words = tuple(w.strip() for w in raw.split("|") if w.strip())
            if len(words) > 20 or any(len(w) > 16 for w in words):
                return None
            out["forbid"] = words
        elif key in bounds:
            if not re.fullmatch(r"\d{1,3}", raw):
                return None
            lo, hi = bounds[key]
            val = int(raw)
            if not (lo <= val <= hi):
                return None
            out[key] = val
        else:
            return None
    return out


def consent_items(text):
    """标准化同意声明区块 [consent]：每行 id:[2|3|4|4.5] 说明文字（档位可省略，默认 3），最多 12 项。"""
    out = {}
    # 新格式一旦出现就拥有明确优先级；空块或非法块不能回退到旧授权。
    normalized = text.replace("\r\n", "\n").splitlines()
    has_new_section = any(line.strip().lower() == "[consent]" for line in normalized)
    lines = rule_lines(text, "consent") if has_new_section else rule_lines(text, "burst:consent")
    for line in lines:
        m = re.fullmatch(r"([a-z_]{1,32})\s*[:：]\s*(?:\[(2|3|4(?:\.5)?)\]\s*)?(\S.*)", line)
        if not m or m[1] in out:
            return {}
        raw_lv = m[2]
        level = 4.5 if raw_lv == "4.5" else (int(raw_lv) if raw_lv else 3)
        label = m[3].strip()
        if not label or len(label) > 80 or len(out) >= 12:
            return {}
        out[m[1]] = (level, label)
    return out


def consent_rules(text):
    """返回 {id: 说明文字}，保持与既有同意状态及提示词拼接接口兼容。"""
    return {cid: label for cid, (_, label) in consent_items(text).items()}


burst_consent_items = consent_items
burst_consent_rules = consent_rules
