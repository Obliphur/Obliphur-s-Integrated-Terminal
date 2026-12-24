# -*- coding: utf-8 -*-
"""能力框架定义、校验、版本差异比对、内置试点框架与单次 AI 生成。"""

from __future__ import annotations

import copy
import json
import re
import time
from typing import Any, Callable


LEVEL_KEYS: tuple[str, ...] = ("I", "II", "III", "IV", "V")
LEVEL_ROMAN: dict[str, str] = {
    "I": "Ⅰ",
    "II": "Ⅱ",
    "III": "Ⅲ",
    "IV": "Ⅳ",
    "V": "Ⅴ",
}
_ROMAN_TO_KEY: dict[str, str] = {v: k for k, v in LEVEL_ROMAN.items()}
LEVEL_RANK_MAP: dict[str, int] = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}
RANK_TO_LEVEL_MAP: dict[int, str] = {v: k for k, v in LEVEL_RANK_MAP.items()}


def level_rank(lvl: str | None) -> int:
    """将能力等级字符串转为 0..5 的序数（未定级或无效返回 0）。"""
    if not lvl:
        return 0
    s = str(lvl).strip()
    if s in _ROMAN_TO_KEY:
        s = _ROMAN_TO_KEY[s]
    s = s.upper()
    return LEVEL_RANK_MAP.get(s, 0)


def rank_to_level(r: int | float | None) -> str:
    """将序数 1..5 转为标准等级键 'I'..'V'（<=0 返回空字符串）。"""
    if r is None:
        return ""
    try:
        iv = int(round(float(r)))
    except (TypeError, ValueError):
        return ""
    if iv <= 0:
        return ""
    iv = max(1, min(5, iv))
    return RANK_TO_LEVEL_MAP[iv]


def format_level_roman(lvl: str | None) -> str:
    """将等级键格式化为罗马数字显示（如 'III' -> 'Ⅲ'）。"""
    r = level_rank(lvl)
    if r <= 0:
        return "待测"
    return LEVEL_ROMAN[RANK_TO_LEVEL_MAP[r]]


def find_ability(fw: dict | None, ability_id: str) -> tuple[dict | None, dict | None]:
    """按子能力 ID 查找所属维度与子能力定义，未找到返回 (None, None)。"""
    if not isinstance(fw, dict) or not ability_id:
        return None, None
    target = str(ability_id).strip()
    for dim in fw.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        for ab in dim.get("sub_abilities") or []:
            if isinstance(ab, dict) and str(ab.get("id") or "") == target:
                return dim, ab
    return None, None


def candidate_abilities_for_chapter(
    fw: dict | None,
    chapter_id: str,
    limit: int = 12,
    strict: bool = False,
) -> list[dict[str, Any]]:
    """返回指定章节相关的精简子能力候选列表；strict=True 时仅返回与该章节显式关联的子能力。"""
    if not isinstance(fw, dict):
        return []
    cid = str(chapter_id or "").strip()
    cap = max(1, int(limit or 12))
    targets = fw.get("chapter_targets") if isinstance(fw.get("chapter_targets"), dict) else {}
    target_ids: set[str] = set()
    if cid and isinstance(targets.get(cid), dict):
        for aid in targets[cid].get("ability_ids") or []:
            if aid:
                target_ids.add(str(aid))

    matched: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    for dim in fw.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        dim_id = str(dim.get("id") or "")
        dim_name = str(dim.get("name") or "")
        for ab in dim.get("sub_abilities") or []:
            if not isinstance(ab, dict):
                continue
            aid = str(ab.get("id") or "")
            if not aid:
                continue
            ch_list = [str(c) for c in (ab.get("chapter_ids") or []) if c]
            item = {
                "id": aid,
                "name": str(ab.get("name") or ""),
                "dimension_id": dim_id,
                "dimension_name": dim_name,
                "chapter_ids": ch_list,
                "knowledge_points": [str(k) for k in (ab.get("knowledge_points") or [])[:6] if k],
            }
            if cid and (aid in target_ids or cid in ch_list):
                matched.append(item)
            else:
                others.append(item)
    if strict:
        return matched[:cap]
    return (matched + others)[:cap]


def _clean_str_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if str(x or "").strip()]


def validate_framework(
    fw: dict | None,
    chapter_ids: list[str] | set[str] | tuple[str, ...] | None = None,
    *,
    forbidden_titles: list[str] | set[str] | tuple[str, ...] | None = None,
    require_rich_fields: bool = False,
) -> tuple[bool, list[str]]:
    """校验能力框架 JSON 结构、唯一性、等级描述完整性、富字段要求与章节目标覆盖。"""
    errors: list[str] = []
    if not isinstance(fw, dict):
        return False, ["能力框架必须是字典对象"]

    if not str(fw.get("course_id") or "").strip():
        errors.append("缺少有效的 course_id")

    version = fw.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        errors.append("version 必须为正整数")

    dims = fw.get("dimensions")
    if not isinstance(dims, list) or not dims:
        errors.append("dimensions 必须是非空列表")
        return False, errors

    seen_dim_ids: set[str] = set()
    seen_ab_ids: set[str] = set()
    all_ab_names: list[str] = []
    valid_chapters: set[str] | None = (
        {str(c).strip() for c in chapter_ids if str(c).strip()}
        if chapter_ids is not None
        else None
    )

    for di, dim in enumerate(dims):
        if not isinstance(dim, dict):
            errors.append(f"dimensions[{di}] 必须是字典")
            continue
        did = str(dim.get("id") or "").strip()
        if not did:
            errors.append(f"dimensions[{di}] 缺少 id")
        elif did in seen_dim_ids:
            errors.append(f"维度 ID 重复：{did}")
        else:
            seen_dim_ids.add(did)

        if not str(dim.get("name") or "").strip():
            errors.append(f"维度 {did or di} 缺少 name")
        if not str(dim.get("description") or "").strip():
            errors.append(f"维度 {did or di} 缺少 description")

        weight = dim.get("weight")
        try:
            wval = float(weight)
            if isinstance(weight, bool) or wval <= 0:
                raise ValueError("weight must be positive")
        except (TypeError, ValueError):
            errors.append(f"维度 {did or di} 的 weight 必须为正数")

        subs = dim.get("sub_abilities")
        if not isinstance(subs, list) or not subs:
            errors.append(f"维度 {did or di} 缺少非空的 sub_abilities")
            continue

        for si, ab in enumerate(subs):
            if not isinstance(ab, dict):
                errors.append(f"维度 {did} 的 sub_abilities[{si}] 必须是字典")
                continue
            aid = str(ab.get("id") or "").strip()
            if not aid:
                errors.append(f"维度 {did} 的 sub_abilities[{si}] 缺少 id")
            elif aid in seen_ab_ids:
                errors.append(f"子能力 ID 重复：{aid}")
            else:
                seen_ab_ids.add(aid)

            ab_name = str(ab.get("name") or "").strip()
            if not ab_name:
                errors.append(f"子能力 {aid or si} 缺少 name")
            else:
                all_ab_names.append(ab_name)
            if not str(ab.get("description") or "").strip():
                errors.append(f"子能力 {aid or si} 缺少 description")

            criteria = ab.get("criteria")
            if not isinstance(criteria, dict):
                errors.append(f"子能力 {aid or si} 缺少 criteria 字典")
            else:
                for lk in LEVEL_KEYS:
                    if not str(criteria.get(lk) or "").strip():
                        errors.append(f"子能力 {aid or si} 的 criteria 缺少有效等级 {lk}")

            if require_rich_fields:
                for rfield, rlabel in (
                    ("observable_behaviors", "可观察的行为表现"),
                    ("assessment_methods", "适用的考察方式"),
                    ("typical_mistakes", "典型失误"),
                ):
                    if not _clean_str_list(ab.get(rfield)):
                        errors.append(f"子能力 {aid or si} 缺少非空的 {rfield}（{rlabel}）")

            ab_chs = ab.get("chapter_ids")
            if ab_chs is not None:
                if not isinstance(ab_chs, list):
                    errors.append(f"子能力 {aid or si} 的 chapter_ids 必须是列表")
                elif valid_chapters is not None:
                    for ch in ab_chs:
                        sch = str(ch).strip()
                        if sch and sch not in valid_chapters:
                            errors.append(f"子能力 {aid} 引用了未知章节：{sch}")

    if forbidden_titles is not None and len(all_ab_names) >= 3:
        norm_forbidden = {_norm_text(t) for t in forbidden_titles if _norm_text(t)}
        if norm_forbidden:
            copied = [nm for nm in all_ab_names if _norm_text(nm) in norm_forbidden]
            if len(copied) * 2 >= len(all_ab_names):
                errors.append(
                    "禁止照搬课程章节/课时标题作为子能力名称（"
                    + f"{len(copied)}/{len(all_ab_names)} 项重名："
                    + "、".join(copied[:4])
                    + "），请按学科核心素养与可迁移能力独立抽象。"
                )

    chapter_targets = fw.get("chapter_targets")
    if not isinstance(chapter_targets, dict):
        errors.append("chapter_targets 必须是字典")
        chapter_targets = {}
    else:
        for ch_id, tgt in chapter_targets.items():
            sch = str(ch_id).strip()
            if valid_chapters is not None and sch not in valid_chapters:
                errors.append(f"chapter_targets 包含未知章节：{sch}")
            if not isinstance(tgt, dict):
                errors.append(f"chapter_targets[{sch}] 必须是字典")
                continue
            if level_rank(tgt.get("target_level")) == 0:
                errors.append(f"章节目标 {sch} 的 target_level 无效：{tgt.get('target_level')}")
            aids = tgt.get("ability_ids")
            if not isinstance(aids, list) or not aids:
                errors.append(f"章节目标 {sch} 缺少非空 ability_ids")
            else:
                for aid in aids:
                    if str(aid) not in seen_ab_ids:
                        errors.append(f"章节目标 {sch} 引用了不存在的子能力：{aid}")
            rdays = tgt.get("review_days")
            try:
                if isinstance(rdays, bool) or int(rdays) <= 0:
                    raise ValueError("review_days must be positive")
            except (TypeError, ValueError):
                errors.append(f"章节目标 {sch} 的 review_days 必须为正整数")

        if valid_chapters is not None:
            for req_ch in sorted(valid_chapters):
                if req_ch not in chapter_targets:
                    errors.append(f"chapter_targets 未覆盖章节：{req_ch}")

    kps = fw.get("knowledge_points")
    if kps is not None:
        if not isinstance(kps, dict):
            errors.append("knowledge_points 必须是字典")
        else:
            for kp_name, kp_meta in kps.items():
                if not isinstance(kp_meta, dict):
                    errors.append(f"知识点 {kp_name} 元数据必须是字典")
                    continue
                for aid in kp_meta.get("ability_ids") or []:
                    if str(aid) not in seen_ab_ids:
                        errors.append(f"知识点 {kp_name} 引用了不存在的子能力：{aid}")
                if valid_chapters is not None:
                    for ch in kp_meta.get("chapter_ids") or []:
                        sch = str(ch).strip()
                        if sch and sch not in valid_chapters:
                            errors.append(f"知识点 {kp_name} 引用了未知章节：{sch}")

    return len(errors) == 0, errors


def _flatten_abilities(fw: dict) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for dim in fw.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        did = str(dim.get("id") or "")
        for ab in dim.get("sub_abilities") or []:
            if isinstance(ab, dict) and ab.get("id"):
                out[str(ab["id"])] = {"dim_id": did, "ab": ab}
    return out


def _ability_signature(ab: dict[str, Any]) -> tuple:
    criteria = ab.get("criteria") if isinstance(ab.get("criteria"), dict) else {}
    return (
        str(ab.get("name") or "").strip(),
        str(ab.get("description") or "").strip(),
        tuple((k, str(criteria.get(k) or "").strip()) for k in LEVEL_KEYS),
        tuple(sorted(str(c) for c in (ab.get("chapter_ids") or []))),
        tuple(sorted(str(k) for k in (ab.get("knowledge_points") or []))),
        tuple(_clean_str_list(ab.get("observable_behaviors"))),
        tuple(_clean_str_list(ab.get("assessment_methods"))),
        tuple(_clean_str_list(ab.get("typical_mistakes"))),
    )


def _norm_text(s: str | None) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def _remap_id_refs(fw: dict[str, Any], id_map: dict[str, str]) -> None:
    if not id_map:
        return
    for tgt in (fw.get("chapter_targets") or {}).values():
        if isinstance(tgt, dict) and isinstance(tgt.get("ability_ids"), list):
            tgt["ability_ids"] = list(
                dict.fromkeys(id_map.get(str(a), str(a)) for a in tgt["ability_ids"])
            )
    for kp_meta in (fw.get("knowledge_points") or {}).values():
        if isinstance(kp_meta, dict) and isinstance(kp_meta.get("ability_ids"), list):
            kp_meta["ability_ids"] = list(
                dict.fromkeys(id_map.get(str(a), str(a)) for a in kp_meta["ability_ids"])
            )


def diff_frameworks(old_fw: dict | None, new_fw: dict) -> dict[str, Any]:
    """比对新旧能力框架，尽量保留未变子能力 ID，记录变更日志并递增版本号。"""
    result = copy.deepcopy(new_fw)
    if not isinstance(old_fw, dict) or not old_fw.get("dimensions"):
        result["version"] = max(1, int(result.get("version") or 1))
        result.setdefault("diff_log", [])
        return result

    old_flat = _flatten_abilities(old_fw)
    old_by_name_desc: dict[tuple[str, str], str] = {}
    old_by_name: dict[str, list[str]] = {}
    for oid, info in old_flat.items():
        ab = info["ab"]
        nm = _norm_text(ab.get("name"))
        ds = _norm_text(ab.get("description"))
        old_by_name_desc[(nm, ds)] = oid
        old_by_name.setdefault(nm, []).append(oid)

    used_old_ids: set[str] = set()
    id_remap: dict[str, str] = {}
    matched_pairs: list[tuple[str, dict[str, Any]]] = []
    unmatched_new: list[dict[str, Any]] = []

    # 第一轮：按显式 ID 精准匹配
    for dim in result.get("dimensions") or []:
        for ab in dim.get("sub_abilities") or []:
            nid = str(ab.get("id") or "")
            if nid in old_flat and nid not in used_old_ids:
                used_old_ids.add(nid)
                matched_pairs.append((nid, ab))

    # 第二轮：按名称+描述或唯一名称匹配，保留旧 ID
    matched_new_obj_ids = {id(ab) for _, ab in matched_pairs}
    for dim in result.get("dimensions") or []:
        for ab in dim.get("sub_abilities") or []:
            if id(ab) in matched_new_obj_ids:
                continue
            nid = str(ab.get("id") or "")
            nm = _norm_text(ab.get("name"))
            ds = _norm_text(ab.get("description"))
            cand = old_by_name_desc.get((nm, ds))
            if not cand or cand in used_old_ids:
                name_cands = [oid for oid in old_by_name.get(nm, []) if oid not in used_old_ids]
                cand = name_cands[0] if len(name_cands) == 1 else None
            if cand and cand not in used_old_ids:
                used_old_ids.add(cand)
                if nid and nid != cand:
                    id_remap[nid] = cand
                    ab["id"] = cand
                matched_pairs.append((cand, ab))
                matched_new_obj_ids.add(id(ab))
            else:
                unmatched_new.append(ab)

    _remap_id_refs(result, id_remap)

    changed: list[dict[str, Any]] = []
    for oid, nab in matched_pairs:
        oab = old_flat[oid]["ab"]
        if _ability_signature(oab) != _ability_signature(nab):
            changed.append({
                "id": oid,
                "old_name": str(oab.get("name") or ""),
                "new_name": str(nab.get("name") or ""),
            })

    removed_ids = sorted(set(old_flat.keys()) - used_old_ids)
    added_ids = [str(ab.get("id") or "") for ab in unmatched_new]

    # 检测拆分/合并
    split_records: list[dict[str, Any]] = []
    merged_records: list[dict[str, Any]] = []
    old_kps_map = {
        oid: {str(k) for k in (old_flat[oid]["ab"].get("knowledge_points") or []) if k}
        for oid in removed_ids
    }
    new_kps_map = {
        str(ab.get("id") or ""): {str(k) for k in (ab.get("knowledge_points") or []) if k}
        for ab in unmatched_new
    }

    # 显式 split_from 或多个新增子能力覆盖同一旧子能力知识点
    for oid in removed_ids:
        okps = old_kps_map.get(oid) or set()
        targets = [
            str(ab.get("id") or "")
            for ab in unmatched_new
            if ab.get("split_from") == oid or (okps and len(okps & new_kps_map.get(str(ab.get("id") or ""), set())) > 0)
        ]
        if len(targets) >= 2:
            split_records.append({"from": oid, "to": targets})

    # 显式 merged_from 或一个新增子能力覆盖多个旧子能力知识点
    for ab in unmatched_new:
        nid = str(ab.get("id") or "")
        nkps = new_kps_map.get(nid) or set()
        explicit_from = ab.get("merged_from")
        if isinstance(explicit_from, list) and len(explicit_from) >= 2:
            merged_records.append({"from": [str(x) for x in explicit_from], "to": nid})
            continue
        sources = [
            oid for oid in removed_ids
            if old_kps_map.get(oid) and len(old_kps_map[oid] & nkps) > 0
        ]
        if len(sources) >= 2:
            merged_records.append({"from": sources, "to": nid})

    new_version = int(old_fw.get("version") or 1) + 1
    result["version"] = new_version
    prev_log = copy.deepcopy(old_fw.get("diff_log") or [])
    prev_log.append({
        "version": new_version,
        "timestamp": int(time.time()),
        "added": added_ids,
        "removed": removed_ids,
        "changed": changed,
        "split": split_records,
        "merged": merged_records,
        "remapped_ids": id_remap,
    })
    result["diff_log"] = prev_log
    return result


def _mk_criteria(l1: str, l2: str, l3: str, l4: str, l5: str) -> dict[str, str]:
    return {"I": l1, "II": l2, "III": l3, "IV": l4, "V": l5}


def _build_math_pilot() -> dict[str, Any]:
    now_ts = int(time.time())
    return {
        "course_id": "oep",
        "version": 1,
        "generated_at": now_ts,
        "model": "builtin",
        "dimensions": [
            {
                "id": "dim_concept",
                "name": "概念理解与表征",
                "description": "准确理解数学定义、符号语言与等价条件转换。",
                "weight": 1.0,
                "sub_abilities": [
                    {
                        "id": "ab_domain_def",
                        "name": "定义域与概念边界辨析",
                        "description": "优先核验定义域、空集边界、开闭端点与量词范围。",
                        "criteria": _mk_criteria(
                            "在提示下识别基本定义域或集合边界。",
                            "能独立求出基础表达式定义域并判断简单包含关系。",
                            "面对复合函数或含参集合能主动先查定义域与空集。",
                            "能准确转换充要条件、命题否定及多约束边界。",
                            "在陌综合情境中跨日复验仍能零遗漏守住定义与边界。",
                        ),
                        "knowledge_points": ["集合运算", "充要条件", "定义域"],
                        "chapter_ids": ["M01", "M02", "M03"],
                    },
                    {
                        "id": "ab_func_prop",
                        "name": "函数性质与等价表征",
                        "description": "识别并转化单调性、奇偶性、对称性与周期性。",
                        "criteria": _mk_criteria(
                            "引导下判断基本初等函数的奇偶与单调区间。",
                            "独立运用定义判断常见函数的单调性与奇偶性。",
                            "能转化抽象函数关系式提取对称中心或周期。",
                            "灵活结合性质比较大小、解函数不等式并论证完备。",
                            "在变式新定义函数中跨日独立完成多性质联动推理。",
                        ),
                        "knowledge_points": ["单调性", "奇偶性", "对称性", "周期性"],
                        "chapter_ids": ["M03"],
                    },
                ],
            },
            {
                "id": "dim_logic",
                "name": "逻辑推理",
                "description": "围绕已知条件进行严谨演绎、反例构造与分类讨论。",
                "weight": 1.2,
                "sub_abilities": [
                    {
                        "id": "ab_case_analysis",
                        "name": "条件分析与分类讨论",
                        "description": "面对含参、不等关系或临界值时建立不重不漏的分类标准。",
                        "criteria": _mk_criteria(
                            "提示下识别题中存在需要讨论的参数或临界点。",
                            "能按单一明显临界点完成两类简单讨论。",
                            "独立确定主分类标准并核验边界端点取舍。",
                            "在多参数或嵌套不等式中完成不重不漏的分层讨论。",
                            "跨日复验陌生综合题仍能构造最简分类并回代核验。",
                        ),
                        "knowledge_points": ["分类讨论", "含参不等式", "单调性", "导数"],
                        "chapter_ids": ["M01", "M02", "M03", "M09"],
                    },
                    {
                        "id": "ab_deduction",
                        "name": "演绎证明与反例检验",
                        "description": "保持推导方向严密，善于用特例与反例证伪错误假设。",
                        "criteria": _mk_criteria(
                            "引导下区分条件与结论并复述基本定理前提。",
                            "能写出简单充分必要条件证明的完整步骤。",
                            "推导时自觉核验定理前提与除数正负符号。",
                            "能用必要性探路或反例迅速排除错误分支。",
                            "在开放与高新颖题中跨日构建无逻辑跳步的严密证明。",
                        ),
                        "knowledge_points": ["充要条件", "命题否定", "不等式证明"],
                        "chapter_ids": ["M01", "M02"],
                    },
                ],
            },
            {
                "id": "dim_visual",
                "name": "直观想象与数形结合",
                "description": "借助图象、几何意义与临界位置直观洞察代数关系。",
                "weight": 1.0,
                "sub_abilities": [
                    {
                        "id": "ab_graph_analysis",
                        "name": "图象分析与零点定位",
                        "description": "利用草图、交点与趋势分析函数零点、值域及参变关系。",
                        "criteria": _mk_criteria(
                            "引导下识别基本函数草图的关键点与增减趋势。",
                            "能绘制常见函数图象并读出零点大致区间。",
                            "能通过数形结合把方程根问题转化为图象交点问题。",
                            "能结合渐近线、切线临界与凹凸性精准锁定参数范围。",
                            "在新情境下跨日独立构建几何直观并严格代数回证。",
                        ),
                        "knowledge_points": ["函数零点", "数形结合", "图象变换"],
                        "chapter_ids": ["M03", "M04", "M09"],
                    },
                ],
            },
            {
                "id": "dim_compute",
                "name": "运算求解与规范",
                "description": "选择合理代数变形路径，稳定完成化简求解与步骤书写。",
                "weight": 1.0,
                "sub_abilities": [
                    {
                        "id": "ab_ineq_transform",
                        "name": "不等式放缩与等价变形",
                        "description": "熟练使用基本不等式、配凑代换与齐次化并核验取等条件。",
                        "criteria": _mk_criteria(
                            "提示下回忆基本不等式形式与适用前提。",
                            "独立完成常规基本不等式求最值并检查正数条件。",
                            "主动完成“一正二定三相等”三项核验并会简单配凑。",
                            "灵活运用 1 的代换、换元或齐次化处理综合最值。",
                            "跨日复验陌生不等式放缩时计算稳定且取等检验完备。",
                        ),
                        "knowledge_points": ["基本不等式", "等价变形", "最值"],
                        "chapter_ids": ["M02", "M09"],
                    },
                ],
            },
            {
                "id": "dim_modeling",
                "name": "抽象建模",
                "description": "从实际问题或长文本中剥离关键变量，建立函数与约束模型。",
                "weight": 0.9,
                "sub_abilities": [
                    {
                        "id": "ab_param_model",
                        "name": "变量抽象与约束翻译",
                        "description": "把文字条件准确翻译为不等式、集合关系或函数表达式。",
                        "criteria": _mk_criteria(
                            "引导下找出文字题中的主要未知量。",
                            "能独立列出单一关系式并标明基本取值范围。",
                            "能把多条文字约束准确翻译为完整的数学条件组。",
                            "面对长情境问题能剥离干扰信息并建立可求解模型。",
                            "在陌生应用或新定义题中跨日完成建模与合理性回检。",
                        ),
                        "knowledge_points": ["函数建模", "集合约束", "新定义"],
                        "chapter_ids": ["M01", "M02", "M03"],
                    },
                ],
            },
            {
                "id": "dim_transfer",
                "name": "综合迁移与反思",
                "description": "跨知识点迁移解法、复盘错因并主动验证结果合理性。",
                "weight": 0.9,
                "sub_abilities": [
                    {
                        "id": "ab_method_transfer",
                        "name": "多解择优与错因复盘",
                        "description": "在变式条件下迁移核心思想，主动回代特例检查结论。",
                        "criteria": _mk_criteria(
                            "在提示下指出上次失误发生的关键步骤。",
                            "能按参考方向完成同类变式题的基本迁移。",
                            "独立解题后能用特殊值或边界值做自检。",
                            "能比较两种解法优劣并把规律迁移到新章节题型。",
                            "跨日复验综合压轴情境时主动防错并提炼通用策略。",
                        ),
                        "knowledge_points": ["综合迁移", "错因复盘", "特例检验"],
                        "chapter_ids": ["M01", "M02", "M03", "M09"],
                    },
                ],
            },
        ],
        "chapter_targets": {
            "M01": {
                "target_level": "IV",
                "ability_ids": ["ab_domain_def", "ab_case_analysis", "ab_deduction"],
                "review_days": 3,
                "summary": "集合与逻辑章：守住空集与端点边界，建立充分必要条件双向严谨推理。",
            },
            "M02": {
                "target_level": "IV",
                "ability_ids": ["ab_case_analysis", "ab_ineq_transform", "ab_deduction"],
                "review_days": 3,
                "summary": "不等式章：核验一正二定三相等，掌握含参二次不等式分层讨论。",
            },
            "M03": {
                "target_level": "IV",
                "ability_ids": ["ab_domain_def", "ab_func_prop", "ab_graph_analysis", "ab_case_analysis", "ab_param_model"],
                "review_days": 3,
                "summary": "函数章：定义域优先，综合运用性质转化与数形结合处理零点和比较大小。",
            },
            "M09": {
                "target_level": "IV",
                "ability_ids": ["ab_case_analysis", "ab_graph_analysis", "ab_ineq_transform", "ab_method_transfer"],
                "review_days": 4,
                "summary": "导数章：切线与单调性讨论零遗漏，灵活结合参变分离与放缩思想。",
            },
        },
        "knowledge_points": {
            "集合运算": {"ability_ids": ["ab_domain_def"], "chapter_ids": ["M01"]},
            "充要条件": {"ability_ids": ["ab_domain_def", "ab_deduction"], "chapter_ids": ["M01"]},
            "基本不等式": {"ability_ids": ["ab_ineq_transform"], "chapter_ids": ["M02"]},
            "含参不等式": {"ability_ids": ["ab_case_analysis"], "chapter_ids": ["M02"]},
            "单调性": {"ability_ids": ["ab_func_prop", "ab_case_analysis"], "chapter_ids": ["M03", "M09"]},
            "奇偶性": {"ability_ids": ["ab_func_prop"], "chapter_ids": ["M03"]},
            "函数零点": {"ability_ids": ["ab_graph_analysis"], "chapter_ids": ["M03", "M09"]},
            "导数": {"ability_ids": ["ab_case_analysis", "ab_graph_analysis"], "chapter_ids": ["M09"]},
        },
        "diff_log": [],
    }


def _build_physics_pilot() -> dict[str, Any]:
    now_ts = int(time.time())
    return {
        "course_id": "physics",
        "version": 1,
        "generated_at": now_ts,
        "model": "builtin",
        "dimensions": [
            {
                "id": "dim_model",
                "name": "物理模型构建",
                "description": "从实际运动情境抽象出质点、圆周临界、天体轨道等理想模型。",
                "weight": 1.1,
                "sub_abilities": [
                    {
                        "id": "ab_circ_model",
                        "name": "圆周临界与约束模型识别",
                        "description": "区分轻绳/内轨与轻杆/管道模型，识别最高点临界速度与变轨条件。",
                        "criteria": _mk_criteria(
                            "引导下说出轻绳与轻杆最高点受力的差异。",
                            "独立写出典型圆周最高点临界速度公式。",
                            "能在复合轨道题中准确判定脱离临界与向心力来源。",
                            "能迁移至双星、天体变轨与斜面圆锥摆多模型切换。",
                            "跨日复验陌生圆周综合题能主动检查模型适用前提。",
                        ),
                        "knowledge_points": ["圆周运动", "临界速度", "天体变轨"],
                        "chapter_ids": ["P04", "P05"],
                    },
                ],
            },
            {
                "id": "dim_force",
                "name": "受力与过程分析",
                "description": "按时间阶段拆解物体受力与运动状态变化，守住矢量方向。",
                "weight": 1.1,
                "sub_abilities": [
                    {
                        "id": "ab_force_decomp",
                        "name": "受力分析与向心力来源分解",
                        "description": "准确绘制受力图，沿半径方向与切线方向建立合力方程。",
                        "criteria": _mk_criteria(
                            "提示下补全圆周运动物体的基本受力。",
                            "独立完成水平圆周运动的受力分析与向心力列式。",
                            "能在竖直或倾斜圆周中正确分解重力并列径向方程。",
                            "能衔接多阶段过程，跟踪共速或脱离瞬间的受力突变。",
                            "跨日复验高新颖情境仍能零漏力零错向完成分解。",
                        ),
                        "knowledge_points": ["受力分析", "向心力", "正交分解"],
                        "chapter_ids": ["P02", "P03", "P05"],
                    },
                ],
            },
            {
                "id": "dim_law",
                "name": "规律运用与推理",
                "description": "正确联立牛顿定律、万有引力、开普勒定律与能量关系进行推演。",
                "weight": 1.2,
                "sub_abilities": [
                    {
                        "id": "ab_gravity_law",
                        "name": "万有引力与守恒律联立推理",
                        "description": "熟练应用黄金代换与高轨低速大周期规律，严守近似与适用条件。",
                        "criteria": _mk_criteria(
                            "引导下写出万有引力充当向心力的基础方程。",
                            "独立运用基本关系比较不同轨道半径的 v、ω、T。",
                            "能灵活运用黄金代换 GM=gR² 完成天体密度与宇宙速度估算。",
                            "能正确处理卫星变轨、双星质心及机械能联立问题。",
                            "跨日复验陌生天体推理题时结论严密且量纲自洽。",
                        ),
                        "knowledge_points": ["万有引力", "黄金代换", "开普勒定律"],
                        "chapter_ids": ["P05"],
                    },
                ],
            },
            {
                "id": "dim_math_tool",
                "name": "数学工具与图像",
                "description": "借助几何关系、三角函数、图像斜率与面积处理物理量关系。",
                "weight": 0.9,
                "sub_abilities": [
                    {
                        "id": "ab_geom_graph",
                        "name": "几何关系与物理图像解读",
                        "description": "快速确定圆心与半径，准确判读图像斜率、截距与比例规律。",
                        "criteria": _mk_criteria(
                            "提示下识别运动图像坐标轴代表的物理量。",
                            "能读出常规 v-t/x-t 图像的斜率与面积含义。",
                            "能在圆周或抛体题中建立正确的角度与半径几何关系。",
                            "能把非标准物理图像转化为线性关系并求取关键参数。",
                            "跨日复验综合图像题能独立完成量纲校验与极值分析。",
                        ),
                        "knowledge_points": ["运动图像", "几何关系", "斜率与截距"],
                        "chapter_ids": ["P01", "P04", "P05"],
                    },
                ],
            },
            {
                "id": "dim_experiment",
                "name": "实验设计与误差反思",
                "description": "理解实验原理、变量控制与误差来源，主动检视结果合理性。",
                "weight": 0.9,
                "sub_abilities": [
                    {
                        "id": "ab_sanity_error",
                        "name": "结果量纲检验与误差分析",
                        "description": "通过极限情形、数量级与系统误差方向反向检验答案。",
                        "criteria": _mk_criteria(
                            "引导下检查数值单位是否统一。",
                            "能主动核验物理量单位并识别常见读数误差。",
                            "能利用量纲或极限情形判断代数表达式正误。",
                            "能系统分析摩擦、空气阻力等对结论的偏大/偏小影响。",
                            "跨日复验陌生设计题能主动提出可验证的误差修正方案。",
                        ),
                        "knowledge_points": ["量纲检验", "误差分析", "极限法"],
                        "chapter_ids": ["P01", "P05"],
                    },
                ],
            },
        ],
        "chapter_targets": {
            "P01": {
                "target_level": "III",
                "ability_ids": ["ab_geom_graph", "ab_sanity_error"],
                "review_days": 3,
                "summary": "直线运动章：掌握图像解读与刹车停止时间校验。",
            },
            "P05": {
                "target_level": "IV",
                "ability_ids": ["ab_circ_model", "ab_force_decomp", "ab_gravity_law", "ab_geom_graph", "ab_sanity_error"],
                "review_days": 3,
                "summary": "圆周运动与万有引力章：辨析绳杆临界模型，熟练联立向心力与黄金代换。",
            },
        },
        "knowledge_points": {
            "圆周运动": {"ability_ids": ["ab_circ_model", "ab_force_decomp"], "chapter_ids": ["P05"]},
            "万有引力": {"ability_ids": ["ab_gravity_law"], "chapter_ids": ["P05"]},
            "黄金代换": {"ability_ids": ["ab_gravity_law"], "chapter_ids": ["P05"]},
            "向心力": {"ability_ids": ["ab_force_decomp"], "chapter_ids": ["P05"]},
        },
        "diff_log": [],
    }


def _build_generic_pilot(course_id: str) -> dict[str, Any]:
    cid = str(course_id or "general").strip() or "general"
    now_ts = int(time.time())
    if cid in ("chinese", "literature"):
        dims_spec = [
            ("dim_reading", "文本细读", "准确把握字词含义、结构脉络与叙事视角。", "ab_text_evidence", "文本依据与关键信息提取", "从原文准确抓取支撑论点的关键细节。"),
            ("dim_reasoning", "论证与思辨", "梳理论证逻辑，形成有层次且可自洽的判断。", "ab_argument_logic", "观点阐释与逻辑连贯", "明确回应问题并建立证据到结论的推理链。"),
            ("dim_aesthetic", "审美鉴赏", "辨析意象、语言风格与情感张力。", "ab_imagery_style", "手法鉴赏与语境体会", "结合具体语境分析修辞与意象效果。"),
            ("dim_expression", "表达规范", "语言精准克制，结构清晰，符合文体要求。", "ab_clarity_style", "表达准确与结构完整", "用词得体且段落衔接自然。"),
        ]
    elif cid in ("english", "gaokao_english"):
        dims_spec = [
            ("dim_comprehension", "语境理解", "结合上下文把握词义、逻辑指代与作者态度。", "ab_context_clue", "上下文线索与指代辨析", "依据语篇线索判断词义与句间关系。"),
            ("dim_coherence", "逻辑连贯", "保持段落衔接、过渡自然与主题聚焦。", "ab_discourse_flow", "语篇衔接与逻辑推进", "合理使用连接手段并维持主旨一致。"),
            ("dim_accuracy", "语言准确", "控制语法时态、固定搭配与句式结构。", "ab_grammar_colloc", "语法控制与地道搭配", "避免中式表达与关键时态/单复数错误。"),
            ("dim_transfer", "表达迁移", "在陌生写作或阅读情境中灵活复用积累表达。", "ab_register_transfer", "文体适配与表达迁移", "根据对象与体裁选用合适语域。"),
        ]
    elif cid in ("chemistry", "biology"):
        dims_spec = [
            ("dim_concept", "概念与表征", "准确运用学科术语、符号与微观/宏观表征。", "ab_term_rep", "核心概念与符号规范", "正确书写术语、过程与关键条件。"),
            ("dim_reasoning", "证据推理", "基于事实、数据与守恒/调控原理推导结论。", "ab_evidence_chain", "因果推断与守恒分析", "给出完整的证据链而非只写结论。"),
            ("dim_modeling", "模型应用", "迁移典型反应或生命系统模型解决新情境问题。", "ab_sys_model", "典型模型迁移与边界判定", "识别模型适用前提及例外条件。"),
            ("dim_experiment", "实验探究", "设计对照实验、控制变量并反思误差。", "ab_control_error", "变量控制与异常结果分析", "明确自变量/因变量并解释实验现象。"),
        ]
    elif cid == "music":
        dims_spec = [
            ("dim_listening", "听觉辨析", "准确辨认音高、音程、节奏型与和声色彩。", "ab_aural_discrim", "音程节奏与调性听辨", "在真实音频或旋律中识别基础结构。"),
            ("dim_theory", "乐理表征", "熟练识读五线谱、调号、拍号与和弦标记。", "ab_notation_read", "谱面识读与标记规范", "无歧义地解读并书写乐理符号。"),
            ("dim_control", "演奏控制", "保持稳定拍速、指法连贯与基础音准。", "ab_pulse_control", "节奏稳定与动作控制", "在完整乐句中维持稳定速度与清晰触键。"),
            ("dim_expression", "音乐表达", "把握乐句呼吸、强弱对比与风格处理。", "ab_phrase_shape", "乐句处理与动态对比", "依据音乐结构作出自然强弱变化。"),
        ]
    else:
        dims_spec = [
            ("dim_concept", "概念理解", "掌握本学科核心术语、规则与基本边界。", "ab_core_concept", "核心概念辨析", "准确理解并复述关键概念及其适用条件。"),
            ("dim_reasoning", "分析推理", "围绕条件进行有据推导与判断。", "ab_structured_reason", "条件拆解与有据推理", "建立从已知到结论的清晰推理链。"),
            ("dim_apply", "方法应用", "在常规与变式任务中稳定运用核心方法。", "ab_method_apply", "方法选择与规范执行", "依据问题特征选择合适方法并完整落地。"),
            ("dim_reflect", "反思迁移", "复盘错误原因并迁移至陌生情境。", "ab_error_transfer", "错因核查与跨情境迁移", "完成独立自检并适应新问题条件。"),
        ]

    dimensions = []
    all_aids = []
    for did, dname, ddesc, aid, aname, adesc in dims_spec:
        all_aids.append(aid)
        dimensions.append({
            "id": did,
            "name": dname,
            "description": ddesc,
            "weight": 1.0,
            "sub_abilities": [
                {
                    "id": aid,
                    "name": aname,
                    "description": adesc,
                    "criteria": _mk_criteria(
                        f"在引导下完成「{aname}」的基础步骤。",
                        f"能独立完成简单情境下的「{aname}」。",
                        f"能稳定应对常见题型中的「{aname}」且无明显遗漏。",
                        f"能在复合或变式情境中高质量展现「{aname}」。",
                        f"跨日复验陌生高新颖情境仍能稳定达成「{aname}」。",
                    ),
                    "knowledge_points": [aname],
                    "chapter_ids": ["CH01"],
                }
            ],
        })

    return {
        "course_id": cid,
        "version": 1,
        "generated_at": now_ts,
        "model": "builtin",
        "dimensions": dimensions,
        "chapter_targets": {
            "CH01": {
                "target_level": "III",
                "ability_ids": all_aids,
                "review_days": 3,
                "summary": f"{cid} 通用默认章节能力目标。",
            }
        },
        "knowledge_points": {
            ab["name"]: {"ability_ids": [ab["id"]], "chapter_ids": ["CH01"]}
            for d in dimensions
            for ab in d["sub_abilities"]
        },
        "diff_log": [],
    }


def _ensure_pilot_rich_fields(fw: dict[str, Any]) -> dict[str, Any]:
    """为内置试点框架补齐 observable_behaviors / assessment_methods / typical_mistakes 富字段（仅供测试与自检）。"""
    for dim in fw.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        for ab in dim.get("sub_abilities") or []:
            if not isinstance(ab, dict):
                continue
            aname = str(ab.get("name") or "该能力").strip()
            if not _clean_str_list(ab.get("observable_behaviors")):
                ab["observable_behaviors"] = [
                    f"能在独立作答中清晰展现「{aname}」的核心判断与步骤。",
                    f"能在变式条件下主动核验「{aname}」相关的边界或前提。",
                ]
            if not _clean_str_list(ab.get("assessment_methods")):
                ab["assessment_methods"] = [
                    "独立限时作答与关键步骤说明",
                    "多问综合情境题与跨章节变式复验",
                ]
            if not _clean_str_list(ab.get("typical_mistakes")):
                ab["typical_mistakes"] = [
                    f"忽略「{aname}」的适用前提或临界边界条件",
                    "跳步推导且未进行结果回代或合理性自检",
                ]
    return fw


def build_pilot_framework(course_id: str) -> dict[str, Any]:
    """构建指定学科的内置试点能力框架（仅供测试/检查脚本使用，禁止在生产路径调用）。"""
    cid = str(course_id or "").strip().lower()
    if cid == "oep":
        return _ensure_pilot_rich_fields(_build_math_pilot())
    if cid == "physics":
        return _ensure_pilot_rich_fields(_build_physics_pilot())
    return _ensure_pilot_rich_fields(_build_generic_pilot(cid or "general"))


BUILTIN_FRAMEWORK_COURSES = ("music", "literature", "english")


def build_builtin_framework(course_id: str) -> dict[str, Any]:
    """为内置三科构建与 Stage 0 技能映射一致的能力框架。

    Stage 0 证据的 ability_id / dimension_id 来自单元的 competency_map，
    框架必须使用同一组 ab_* / dim_*，否则画像统计找不到证据。章节直接使用
    Stage 0 单元，保证章节筛选与章节目标能对应上。
    """
    cid = str(course_id or "").strip().lower()
    if cid not in BUILTIN_FRAMEWORK_COURSES:
        raise ValueError("内置课程能力框架仅支持 music / literature / english")
    fw = _ensure_pilot_rich_fields(_build_generic_pilot(cid))
    from .stage0 import STAGE0_CONTENT, unit_sort_key

    pack = STAGE0_CONTENT.get(cid) or {}
    units = dict(pack.get("units") or {})
    exam = pack.get("exam")
    if isinstance(exam, dict) and exam.get("unit_id"):
        units[str(exam["unit_id"])] = exam

    ability_ids = {
        str(ab.get("id") or "")
        for dim in (fw.get("dimensions") or [])
        if isinstance(dim, dict)
        for ab in (dim.get("sub_abilities") or [])
        if isinstance(ab, dict) and ab.get("id")
    }
    chapter_targets: dict[str, dict[str, Any]] = {}
    by_ability: dict[str, list[str]] = {aid: [] for aid in ability_ids}
    for uid in sorted(units.keys(), key=unit_sort_key):
        unit = units.get(uid)
        if not isinstance(unit, dict):
            continue
        cmap = unit.get("competency_map") if isinstance(unit.get("competency_map"), dict) else {}
        mapped: list[str] = []
        for sid in unit.get("skill_ids") or []:
            entry = cmap.get(sid)
            aid = str(entry.get("ability") or "") if isinstance(entry, dict) else ""
            if aid in ability_ids and aid not in mapped:
                mapped.append(aid)
        if not mapped:
            continue
        title = str(unit.get("title") or uid)
        chapter_targets[str(uid)] = {
            "target_level": "III",
            "ability_ids": mapped,
            "review_days": 3,
            "summary": str(unit.get("objective") or title)[:240],
        }
        for aid in mapped:
            by_ability[aid].append(str(uid))

    fw["chapter_targets"] = chapter_targets
    fw["knowledge_points"] = {}
    for dim in fw.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        for ab in dim.get("sub_abilities") or []:
            if not isinstance(ab, dict):
                continue
            aid = str(ab.get("id") or "")
            chs = list(by_ability.get(aid) or [])
            ab["chapter_ids"] = chs
            name = str(ab.get("name") or aid)
            fw["knowledge_points"][name] = {"ability_ids": [aid], "chapter_ids": list(chs)}
    return fw


def builtin_framework_aligned(course_id: str, fw: dict[str, Any] | None) -> bool:
    """内置三科框架是否已经采用 Stage 0 的规范能力 ID 与单元章节。"""
    if not isinstance(fw, dict):
        return False
    try:
        canonical = build_builtin_framework(course_id)
    except ValueError:
        return False

    def _ability_ids(obj: dict[str, Any]) -> list[str]:
        return [
            str(ab.get("id") or "")
            for dim in (obj.get("dimensions") or [])
            if isinstance(dim, dict)
            for ab in (dim.get("sub_abilities") or [])
            if isinstance(ab, dict)
        ]

    if _ability_ids(fw) != _ability_ids(canonical):
        return False
    dim_ids = [str(d.get("id") or "") for d in (fw.get("dimensions") or []) if isinstance(d, dict)]
    canon_dim_ids = [str(d.get("id") or "") for d in (canonical.get("dimensions") or []) if isinstance(d, dict)]
    if dim_ids != canon_dim_ids:
        return False
    targets = fw.get("chapter_targets") if isinstance(fw.get("chapter_targets"), dict) else {}
    canon_targets = canonical.get("chapter_targets") or {}
    if set(targets.keys()) != set(canon_targets.keys()):
        return False
    for cid, target in targets.items():
        ctarget = canon_targets.get(cid) or {}
        if not isinstance(target, dict):
            return False
        if list(target.get("ability_ids") or []) != list(ctarget.get("ability_ids") or []):
            return False
    return True


def _extract_json_dict(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return copy.deepcopy(raw)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if m:
        text = m.group(1).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def generate_framework_ai(
    course_id: str,
    outline_text: str,
    chapter_targets_hint: dict[str, Any] | str | None,
    chat_fn: Callable[[str, str], Any] | None,
    old_fw: dict | None = None,
    *,
    forbidden_titles: list[str] | set[str] | tuple[str, ...] | None = None,
) -> tuple[dict | None, str]:
    """单次请求 AI 独立生成单学科素养框架，严格校验富字段与反照搬规则；任何失败均保留旧框架不变。"""
    cid = str(course_id or "").strip()
    if not cid:
        return old_fw, "缺少有效的学科 course_id"
    if chat_fn is None:
        return old_fw, "未配置模型调用函数，已保留现有能力框架"

    system_prompt = (
        "你是独立的学科素养教研架构师。请依据整门学科的培养目标与章节大纲独立设计可长期演进的素养评价体系"
        "（即使尚未生成任何微课也必须独立完成）。"
        "严格输出唯一一个合法 JSON 对象，不得输出任何解释文字、注释或多余字段。"
        "必需顶层字段：course_id, version, generated_at, model, dimensions, chapter_targets, knowledge_points, diff_log。"
        "每个 dimension 含 id, name, description, weight(>0), sub_abilities(非空)。"
        "每个 sub_ability 必须包含："
        "id, name, description, "
        "criteria(必须同时含 I, II, III, IV, V 五个非空字符串), "
        "observable_behaviors(非空字符串数组：可观察的行为表现), "
        "assessment_methods(非空字符串数组：适用的考察方式), "
        "typical_mistakes(非空字符串数组：典型失误), "
        "knowledge_points(字符串数组), chapter_ids(字符串数组，鼓励跨章节复用绑定)。"
        "严禁将章节名或课时标题直接照搬为子能力名称，也严禁按大纲目录一对一复制树状结构。"
        "每个 chapter_target 含 target_level(I..V), ability_ids(必须引用已有 sub_ability id，体现章节与素养的多对多映射), review_days(正整数), summary。"
    )
    payload: dict[str, Any] = {
        "course_id": cid,
        "outline_text": str(outline_text or "")[:6000],
        "chapter_targets_hint": chapter_targets_hint,
    }
    if forbidden_titles:
        clean_forb = [str(t).strip() for t in forbidden_titles if str(t or "").strip()]
        if clean_forb:
            payload["forbidden_ability_names_hint"] = clean_forb[:80]
    if isinstance(old_fw, dict) and old_fw.get("dimensions"):
        existing_abilities = [
            {"id": ab["id"], "name": ab["name"], "dimension_id": d["id"]}
            for d in old_fw.get("dimensions") or []
            if isinstance(d, dict)
            for ab in d.get("sub_abilities") or []
            if isinstance(ab, dict) and ab.get("id")
        ]
        payload["preserve_ability_ids_hint"] = existing_abilities[:60]

    try:
        raw_reply = chat_fn(system_prompt, json.dumps(payload, ensure_ascii=False))
    except Exception as exc:
        return old_fw, f"生成能力框架请求失败，已保留旧框架：{exc}"

    parsed = _extract_json_dict(raw_reply)
    if not isinstance(parsed, dict):
        return old_fw, "模型返回内容不是合法 JSON，已保留旧框架"

    parsed["course_id"] = cid
    parsed.setdefault("version", int((old_fw or {}).get("version") or 1))
    parsed.setdefault("generated_at", int(time.time()))
    parsed.setdefault("model", "ai")
    parsed.setdefault("diff_log", [])

    ok, errors = validate_framework(
        parsed,
        forbidden_titles=forbidden_titles,
        require_rich_fields=True,
    )
    if not ok:
        return old_fw, "能力框架校验未通过，已保留旧框架：" + "；".join(errors[:5])

    merged = diff_frameworks(old_fw, parsed) if isinstance(old_fw, dict) else parsed
    ok2, errors2 = validate_framework(
        merged,
        forbidden_titles=forbidden_titles,
        require_rich_fields=True,
    )
    if not ok2:
        return old_fw, "能力框架差异合并后校验未通过，已保留旧框架：" + "；".join(errors2[:5])

    return merged, ""


def _normalize_part_count(part_count: int | None) -> int:
    try:
        n = int(part_count or 1)
    except (TypeError, ValueError):
        n = 1
    if n <= 1:
        return 1
    if n <= 3:
        return 3
    return 5


def build_assessment_plan_targets(
    fw: dict[str, Any] | None,
    decision: dict[str, Any] | None = None,
    chapter_id: str = "",
    part_count: int = 1,
) -> list[dict[str, Any]]:
    """出题前从已保存素养框架选定 1/3/5 个子能力考核目标（严格章节匹配，绝不造假）。"""
    if not isinstance(fw, dict) or not fw.get("dimensions"):
        return []
    n_parts = _normalize_part_count(part_count)
    cid = str(chapter_id or "").strip()
    dec = decision if isinstance(decision, dict) else {}
    ch_targets = fw.get("chapter_targets") if isinstance(fw.get("chapter_targets"), dict) else {}
    ch_target_level = ""
    if cid and isinstance(ch_targets.get(cid), dict):
        tl = str(ch_targets[cid].get("target_level") or "").strip().upper()
        if level_rank(tl) > 0:
            ch_target_level = tl
    default_level = str(dec.get("target_level") or ch_target_level or "III").strip().upper()
    if level_rank(default_level) == 0:
        default_level = "III"

    pool: list[tuple[dict[str, Any], dict[str, Any]]] = []
    seen_ids: set[str] = set()

    dec_aid = str(dec.get("target_ability_id") or "").strip()
    if dec_aid:
        dim, ab = find_ability(fw, dec_aid)
        if dim and ab:
            pool.append((dim, ab))
            seen_ids.add(dec_aid)

    if cid:
        for cand in candidate_abilities_for_chapter(fw, cid, limit=24, strict=True):
            aid = str(cand.get("id") or "").strip()
            if not aid or aid in seen_ids:
                continue
            dim, ab = find_ability(fw, aid)
            if dim and ab:
                pool.append((dim, ab))
                seen_ids.add(aid)

    if not pool:
        return []

    out: list[dict[str, Any]] = []
    for idx in range(1, n_parts + 1):
        dim, ab = pool[(idx - 1) % len(pool)]
        criteria = ab.get("criteria") if isinstance(ab.get("criteria"), dict) else {}
        t_lvl = default_level
        crit_text = str(criteria.get(t_lvl) or criteria.get("III") or "").strip()
        out.append({
            "part_index": idx,
            "ability_id": str(ab.get("id") or ""),
            "dimension_id": str(dim.get("id") or ""),
            "ability_name": str(ab.get("name") or ""),
            "target_level": t_lvl,
            "criteria_text": crit_text,
            "typical_mistakes": _clean_str_list(ab.get("typical_mistakes")),
        })
    return out


def format_generation_competency_prompt(
    targets: list[dict[str, Any]],
    *,
    user_ability_notes: dict[str, dict[str, Any]] | None = None,
    today_day: str = "",
) -> str:
    """生成出题前注入提示词，要求命题模型按预设小问目标与学生个人近期记录输出 assessment_plan。"""
    if not targets:
        return ""
    notes = user_ability_notes if isinstance(user_ability_notes, dict) else {}
    lines = ["【素养考核规划（必须严格对齐）】"]
    for t in targets:
        tm = "；".join((t.get("typical_mistakes") or [])[:2])
        line = (
            f"第 {t['part_index']} 问：目标子能力 {t['ability_id']}《{t['ability_name']}》"
            f"（维度 {t['dimension_id']}，目标等级 {t['target_level']}）"
        )
        if t.get("criteria_text"):
            line += f"，判据：{t['criteria_text']}"
        if tm:
            line += f"，典型失误参考：{tm}"
        st = notes.get(str(t.get("ability_id") or ""))
        if isinstance(st, dict):
            u_parts: list[str] = []
            u_status = str(st.get("status") or "").strip()
            u_cause = str(st.get("recent_cause") or "").strip()
            u_due = str(st.get("due_day") or "").strip()
            fail_cnt = int(st.get("independent_fail_count") or 0)
            if u_status in ("有失误记录", "待复验"):
                u_parts.append(f"状态={u_status}")
            if fail_cnt > 0:
                u_parts.append(f"独立失误{fail_cnt}次")
            if u_due and today_day and u_due <= today_day:
                u_parts.append("已到延迟复验日")
            if u_cause:
                u_parts.append(f"本人近期错因={u_cause[:80]}")
            if u_parts:
                line += f"；学生个人证据：{'，'.join(u_parts)}（请优先针对该个人薄弱点换情境设计纠偏变式）"
        lines.append(line)
    lines.append(
        f"请确保题目结构恰为 {len(targets)} 个可独立判定的作答点/小问，并在返回 JSON 中附加 assessment_plan 数组："
        '[{"part_index":1,"ability_id":"...","dimension_id":"...","focus":"本问考核点","target_level":"III"}]。'
    )
    return "\n".join(lines)


def normalize_assessment_plan(
    raw_plan: Any,
    fallback_targets: list[dict[str, Any]] | None,
    fw: dict[str, Any] | None,
    part_count: int = 1,
) -> list[dict[str, Any]]:
    """逐项核验出题返回的 assessment_plan（ability_id 必须真实存在于已保存 fw 中）。"""
    if not isinstance(fw, dict) or not fw.get("dimensions"):
        return []
    n_parts = _normalize_part_count(part_count)

    fb_by_idx: dict[int, dict[str, Any]] = {}
    for idx, t in enumerate(fallback_targets or [], start=1):
        if not isinstance(t, dict):
            continue
        p_idx = int(t.get("part_index") or idx)
        aid = str(t.get("ability_id") or "").strip()
        dim, ab = find_ability(fw, aid)
        if dim and ab:
            fb_by_idx[p_idx] = {
                "part_index": p_idx,
                "ability_id": aid,
                "dimension_id": str(dim.get("id") or ""),
                "ability_name": str(ab.get("name") or ""),
                "focus": str(t.get("focus") or "").strip(),
                "target_level": str(t.get("target_level") or "III").strip().upper() or "III",
            }

    raw_by_idx: dict[int, dict[str, Any]] = {}
    if isinstance(raw_plan, list):
        for idx, row in enumerate(raw_plan, start=1):
            if not isinstance(row, dict):
                continue
            try:
                p_idx = int(row.get("part_index") or idx)
            except (TypeError, ValueError):
                p_idx = idx
            aid = str(row.get("ability_id") or "").strip()
            dim, ab = find_ability(fw, aid)
            if not (dim and ab):
                continue
            t_lvl = str(row.get("target_level") or "III").strip().upper()
            if level_rank(t_lvl) == 0:
                t_lvl = "III"
            raw_by_idx[p_idx] = {
                "part_index": p_idx,
                "ability_id": aid,
                "dimension_id": str(dim.get("id") or ""),
                "ability_name": str(ab.get("name") or ""),
                "focus": str(row.get("focus") or "").strip()[:200],
                "target_level": t_lvl,
            }

    result: list[dict[str, Any]] = []
    for p_idx in range(1, n_parts + 1):
        entry = raw_by_idx.get(p_idx) or fb_by_idx.get(p_idx)
        if entry:
            result.append(dict(entry))
    # 若模型输出了超出 n_parts 但全部合法的条目，按顺序保留已校验项
    if not result and raw_by_idx:
        result = [raw_by_idx[k] for k in sorted(raw_by_idx.keys())]
    return result


def format_grading_competency_prompt(
    assessment_plan: list[dict[str, Any]] | None,
    fw: dict[str, Any] | None,
) -> str:
    """生成附着在批改请求中的严格逐问归因指令。"""
    if not assessment_plan or not isinstance(fw, dict) or not fw.get("dimensions"):
        return ""
    valid_items = []
    for row in assessment_plan:
        if not isinstance(row, dict):
            continue
        aid = str(row.get("ability_id") or "").strip()
        dim, ab = find_ability(fw, aid)
        if not (dim and ab):
            continue
        t_lvl = str(row.get("target_level") or "III").strip().upper()
        if level_rank(t_lvl) == 0:
            t_lvl = "III"
        criteria = ab.get("criteria") if isinstance(ab.get("criteria"), dict) else {}
        valid_items.append({
            "part_index": int(row.get("part_index") or (len(valid_items) + 1)),
            "ability_id": aid,
            "dimension_id": str(dim.get("id") or ""),
            "ability_name": str(ab.get("name") or ""),
            "target_level": t_lvl,
            "criteria": str(criteria.get(t_lvl) or "").strip(),
        })
    if not valid_items:
        return ""
    return (
        "\n【逐问素养归因要求】请仅输出唯一一个合法 JSON 对象（不要用 Markdown 围栏），字段为："
        '{"passed":布尔值,"feedback":"简明批改评语","competency_evidence":['
        '{"part_index":1,"ability_id":"...","dimension_id":"...","passed":布尔值,'
        '"cause":"错因简述（通过可为空）","evidence_text":"学生原文/手写转写/图元观察关键依据",'
        '"evidence_source":"image_transcription|typed_text|diagram_observation","target_level":"III"}]}。'
        "若 verdict 为 UNREADABLE/CONFLICT/QUESTION_INVALID 或转录置信度为 low，必须返回空数组 competency_evidence: []。"
        "其中 competency_evidence 必须逐问严格对应以下考核规划，禁止编造未列出的 ability_id："
        + json.dumps(valid_items, ensure_ascii=False)
    )


def extract_competency_evidence(raw_reply: Any) -> list[dict[str, Any]]:
    """从批改模型原始输出中安全提取 competency_evidence 数组。"""
    obj = _extract_json_dict(raw_reply)
    if not isinstance(obj, dict):
        return []
    verdict = str(obj.get("verdict") or "").strip().upper()
    if verdict in ("UNREADABLE", "CONFLICT", "QUESTION_INVALID"):
        return []
    if str(obj.get("transcription_confidence") or "").strip().lower() == "low":
        return []
    ev = obj.get("competency_evidence")
    if not isinstance(ev, list):
        return []
    out: list[dict[str, Any]] = []
    for x in ev:
        if not isinstance(x, dict):
            continue
        row = dict(x)
        src = str(row.get("evidence_source") or "").strip()
        if src and src not in ("image_transcription", "typed_text", "diagram_observation"):
            row["evidence_source"] = "image_transcription"
        out.append(row)
    return out
