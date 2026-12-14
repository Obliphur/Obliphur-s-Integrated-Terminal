# -*- coding: utf-8 -*-
"""高考生物原生课程模块：课标 B01–B08 目录、必背长句表达与概念边界清单、结构化图表大题与因果链阅卷。"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from .course_ai import call_model_text
from .diagram_renderer import render_diagram
from .gaokao_rubric import (
    EXERCISE_JSON_RULE, exercise_answer, question_metadata, extract_index_items, extract_json_object,
    format_axis_rubric,
    clean_question_prompt, question_text,
    norm_objective_answer, parse_eval_verdict,
    planned_coverage, practice_hint, record_practice_result, remember_exercise, restore_practice_state,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .storage import CourseSubjectStore


# 依据《普通高中生物学课程标准（2017年版2020年修订）》必修1-2 + 选择性必修1-3 + 2026 新高考生物命题趋势
GAOKAO_BIOLOGY_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "B01",
        "name": "分子与细胞结构",
        "scope": "细胞中的元素与化合物、生物膜系统、细胞器分工合作、物质跨膜运输（主动运输/胞吞胞吐）",
        "prerequisites": [],
        "teaching_focus": "紧扣「结构与功能相适应」生命观念，辨析易混概念边界（如载体蛋白与通道蛋白、自由扩散与协助扩散、原核与真核细胞器差异）。",
        "must_memorize": [
            "通道蛋白只容许与自身通道直径和形状相适配、大小和电荷相适宜的分子或离子通过，转运时不与被转运物质结合",
            "生物膜系统包括细胞膜、细胞器膜和核膜，仅真核细胞具有；原核细胞有细胞膜但无生物膜系统",
            "长句规范：分泌蛋白合成运输路径——核糖体合成肽链 → 内质网加工折叠 → 囊泡 → 高尔基体进一步修饰分类包装 → 囊泡 → 细胞膜胞吐分泌（线粒体供能）",
        ],
    },
    {
        "id": "B02",
        "name": "细胞代谢（酶、ATP、呼吸与光合作用）",
        "scope": "酶的特性与曲线、ATP 与能量代谢、有氧/无氧呼吸场所与产物、光反应与暗反应耦合、净光合与光补偿/饱和点",
        "prerequisites": ["B01"],
        "teaching_focus": "2026 高考高频大题：农光互补/光呼吸/逆境胁迫下的净光合曲线与气孔导度分析，强调「气孔因素 vs 非气孔因素」因果链长句表述。",
        "must_memorize": [
            "真正光合速率 = 净光合速率 + 呼吸速率；测真正光合时需同时在黑暗条件下测呼吸速率",
            "气孔限制 vs 非气孔限制判据：若胞间 CO2 浓度（Ci）下降且气孔导度下降 → 气孔因素；若气孔导度下降但 Ci 反而升高 → 非气孔因素（叶绿体/暗反应酶活性受损）",
            "长句规范：突然停止光照，光反应产生的 ATP 和 NADPH 减少 → C3 还原受阻 → 短时间内 C3 含量上升、C5 含量下降",
        ],
    },
    {
        "id": "B03",
        "name": "细胞生命历程（分裂、分化、衰老与凋亡）",
        "scope": "有丝分裂与减数分裂图像及核 DNA/染色体数量变化、细胞分化与全能性、细胞自噬与凋亡",
        "prerequisites": ["B01"],
        "teaching_focus": "区分减数分裂异常（同源染色体未分离 vs 姐妹染色单体未分离）导致的配子类型，以及细胞凋亡（基因编程）与坏死的本质差异。",
        "must_memorize": [
            "减Ⅰ后期同源染色体分离（等位基因分离、非同源染色体自由组合）；减Ⅱ后期着丝粒分裂、姐妹染色单体分开",
            "细胞凋亡是由基因决定的细胞自动结束生命的过程（对机体有利）；细胞坏死是极端物理/化学因素导致的病理性死亡",
        ],
    },
    {
        "id": "B04",
        "name": "遗传规律、伴性遗传与分子电泳定位（遗传大题核心）",
        "scope": "孟德尔定律与 9:3:3:1 变式、伴性遗传与系谱图、PCR 电泳条带基因定位、实验杂交方案设计",
        "prerequisites": ["B03"],
        "teaching_focus": "2026 新高考遗传大题核心：减少机械复杂概率计算，强化「系谱图 + PCR 电泳条带联合定位」以及「设计杂交实验验证基因位置/显隐性」的长句方案书写。",
        "must_memorize": [
            "系谱图判断口诀：「无中生有为隐性，隐性遗传看女病，父子患病为伴性（常隐看父子正常）」；「有中生无为显性，显性遗传看男病，母女患病为伴性」",
            "验证基因位于常染色体还是 X 染色体（已知显隐性）：选用「隐性雌性 × 显性雄性」，若子代雌性全显性、雄性全隐性则为伴 X 遗传",
            "电泳条带与基因型对应：杂合子同时出现野生型与突变型两条带；若某男性仅有一条带且表现为患病，需结合母亲/女儿条带排除常染色体纯合可能",
        ],
    },
    {
        "id": "B05",
        "name": "遗传的分子基础与变异进化",
        "scope": "DNA 复制与中心法则、表观遗传（DNA 甲基化/组蛋白修饰）、基因突变/重组/染色体变异、现代生物进化理论",
        "prerequisites": ["B04"],
        "teaching_focus": "聚焦表观遗传（碱基序列不变但表型可遗传改变）、基因编辑与育种原理分析。",
        "must_memorize": [
            "表观遗传核心表述：基因的碱基序列保持不变，但基因表达和表型发生可遗传变化的现象（如启动子区 DNA 甲基化抑制 RNA 聚合酶结合，从而抑制转录）",
            "原核生物转录与翻译可同时同地进行；真核生物细胞核内先转录加工，再经核孔进入细胞质翻译",
        ],
    },
    {
        "id": "B06",
        "name": "稳态与调节（神经、体液、免疫与植物激素）",
        "scope": "反射弧与动作电位、突触传递与药物阻断机制、血糖/体温/水盐分级与反馈调节、体液/细胞免疫与免疫逃逸、植物激素协同拮抗",
        "prerequisites": ["B01"],
        "teaching_focus": "2026 高考高频情境（疾病防控、肿瘤免疫治疗、神经-免疫调控）：重在画清「刺激→感受器/靶细胞→信号通路→效应」因果链与对照实验柱状图分析。",
        "must_memorize": [
            "动作电位产生与恢复：Na+ 内流（协助扩散）引起去极化形成动作电位；K+ 外流（协助扩散）引起复极化恢复静息电位；Na+-K+ 泵（主动运输）维持膜内外离子浓度差",
            "兴奋在神经元间单向传递原因：神经递质只存在于突触小泡中，只能由突触前膜释放，然后作用于突触后膜上的特异性受体",
            "免疫调节长句：肿瘤细胞表面高表达 PD-L1 与细胞毒性 T 细胞表面 PD-1 结合，抑制 T 细胞活化增殖，从而实现免疫逃逸",
        ],
    },
    {
        "id": "B07",
        "name": "种群、群落与生态系统",
        "scope": "种群密度调查与 J/S 型增长、群落演替与生态位、能量流动与物质循环、碳中和与生态修复",
        "prerequisites": ["B02"],
        "teaching_focus": "紧扣碳中和与生态修复情境：能量传递效率计算（同化量之比）、生态位分化减少竞争、反馈调节维持稳态。",
        "must_memorize": [
            "能量流动特点：单向流动、逐级递减；相邻营养级传递效率 = 下一营养级同化量 / 上一营养级同化量 × 100%（一般 10%–20%）",
            "粪便中的能量不属于该营养级的同化量，而属于上一营养级流向分解者的能量",
            "群落中物种生态位分化意义：有利于不同生物充分利用环境资源，减小种间竞争",
        ],
    },
    {
        "id": "B08",
        "name": "生物技术与工程（发酵、细胞工程与基因工程）",
        "scope": "无菌技术与微生物筛选计数、植物组织培养与单克隆抗体、PCR 引物设计与限制酶双酶切、重组质粒鉴定",
        "prerequisites": ["B05"],
        "teaching_focus": "2026 高考选必三压轴核心：PCR 引物 5'→3' 方向与酶切位点添加（双酶切防自身环化与反向连接）、工程菌抗肿瘤实验设计。",
        "must_memorize": [
            "PCR 引物设计铁律：DNA 聚合酶只能从引物的 3' 端延伸子链；引物 5' 端可添加限制酶识别序列与保护碱基，且两条引物需分别与目的基因两条模板链的 3' 端互补",
            "双酶切优点：使用两种不同限制酶切割目的基因和质粒，可防止目的基因自身环化、质粒自身环化以及目的基因与质粒反向连接",
            "单克隆抗体两次筛选：第一次用选择培养基筛选出杂交瘤细胞；第二次用克隆化培养和抗体检测筛选出能分泌所需特异性抗体的杂交瘤细胞",
        ],
    },
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> Any:
    return extract_json_object(text)


def _verified_local_exercise(module_id: str, difficulty: str) -> dict[str, Any]:
    """当未配置模型或模型不可用时，提供带结构化图表的 2026 新高考生物兜底大题。"""
    if module_id == "B04":
        spec = {
            "type": "gel_electrophoresis",
            "title": "某单基因遗传病家系 PCR 电泳条带图（A/a 基因）",
            "band_labels": ["条带1 (正常基因)", "条带2 (致病基因)"],
            "lanes": [
                {"name": "Ⅰ-1(男,正常)", "bands": [0]},
                {"name": "Ⅰ-2(女,正常)", "bands": [0, 1]},
                {"name": "Ⅱ-1(男,患病)", "bands": [1]},
                {"name": "Ⅱ-2(女,正常)", "bands": [0, 1]},
            ],
        }
        return {
            "stem": (
                "【遗传规律与分子电泳定位大题】\n"
                "某单基因遗传病由等位基因 A/a 控制。研究人员对某家系 4 名成员（Ⅰ-1 正常男性、Ⅰ-2 正常女性、Ⅱ-1 患病男性、Ⅱ-2 正常女性）的相关基因进行 PCR 扩增与电泳检测，结果如上图所示。\n\n"
                "请回答：\n"
                "(1) 据图判断该遗传病的遗传方式为__________（常染色体隐性 / 伴 X 染色体隐性），并写出你的判断依据（长句因果表述）。\n"
                "(2) Ⅱ-2 的基因型为__________；若 Ⅱ-2 与一名表型正常的男性婚配，生育患病男孩的概率为__________。\n"
                "(3) 若要通过一次杂交实验在果蝇中验证某隐性突变性状（红眼/白眼）位于常染色体还是 X 染色体上，请写出亲本杂交组合及预期结果结论。"
            ),
            "diagram_svg": render_diagram(spec),
            "solution": (
                "(1) **伴 X 染色体隐性遗传**。判断依据：Ⅰ-1 与 Ⅰ-2 均表型正常却生出患病儿子 Ⅱ-1，说明该病为隐性遗传病；且电泳结果显示 Ⅰ-1 仅含正常基因（条带 1），不含致病基因（条带 2），若为常染色体隐性遗传则 Ⅰ-1 必为携带者（应有两条带），故致病基因只能位于 X 染色体上。\n"
                "(2) Ⅱ-2 基因型为 $X^A X^a$；正常男性基因型为 $X^A Y$，生育患病男孩（$X^a Y$）的概率为 $\\frac{1}{4}$。\n"
                "(3) 杂交组合：**白眼雌果蝇 × 红眼雄果蝇**。若子代雌果蝇全为红眼、雄果蝇全为白眼，则该基因位于 X 染色体上；若子代雌雄果蝇全为红眼（或雌雄表型比例一致），则该基因位于常染色体上。"
            ),
            "answer": "伴X染色体隐性遗传; X^A X^a; 1/4",
            "difficulty": difficulty,
            "verified": True,
        }
    if module_id == "B06":
        spec = {
            "type": "bar_chart",
            "title": "PD-1 抗体与工程菌联合治疗对小鼠肿瘤体积的影响（第 14 天）",
            "y_label": "肿瘤体积 / mm³",
            "bars": [
                {"label": "生理盐水对照", "value": 980, "color": "#526459"},
                {"label": "单独工程菌", "value": 640, "color": "#72531c"},
                {"label": "单独PD-1抗体", "value": 590, "color": "#355c7d"},
                {"label": "联合治疗组", "value": 210, "color": "#243d33"},
            ],
        }
        return {
            "stem": (
                "【免疫调节与实验探究大题 · 肿瘤免疫治疗】\n"
                "肿瘤细胞表面高表达的 PD-L1 可与细胞毒性 T 细胞表面的 PD-1 结合，抑制 T 细胞活化，导致免疫逃逸。科研团队利用改造工程菌与 PD-1 抗体对荷瘤小鼠进行分组干预，第 14 天测得各组平均肿瘤体积如上图所示。\n\n"
                "请回答：\n"
                "(1) 正常情况下，机体清除肿瘤细胞主要依赖__________免疫中的__________细胞直接裂解靶细胞。\n"
                "(2) 结合柱状图数据，说明联合治疗组效果显著优于单独用药组的实验结论。\n"
                "(3) 请用规范生物学长句解释：注射 PD-1 抗体为何能够抑制肿瘤生长？"
            ),
            "diagram_svg": render_diagram(spec),
            "solution": (
                "(1) 细胞；细胞毒性 T。\n"
                "(2) 与生理盐水对照组（980 mm³）相比，单独工程菌（640 mm³）和单独 PD-1 抗体（590 mm³）均能显著减小肿瘤体积，而联合治疗组肿瘤体积最小（210 mm³），说明二者联合使用具有协同抗肿瘤效应。\n"
                "(3) PD-1 抗体与细胞毒性 T 细胞表面的 PD-1 特异性结合，阻断了肿瘤细胞表面 PD-L1 与 PD-1 的结合，解除对细胞毒性 T 细胞活化和增殖的抑制，增强细胞免疫对肿瘤细胞的识别与裂解作用。"
            ),
            "answer": "细胞; 细胞毒性T; 阻断PD-1/PD-L1结合解除T细胞抑制",
            "difficulty": difficulty,
            "verified": True,
        }
    spec = {
        "type": "xy_plot",
        "title": "不同光照强度下甲、乙两种植物的净光合速率曲线",
        "x_label": "光照强度 / klx",
        "y_label": "净光合速率",
        "series": [
            {"name": "植物甲(阳生)", "points": [[0, -4], [2, 0], [6, 8], [10, 14], [14, 15], [16, 15]]},
            {"name": "植物乙(阴生)", "points": [[0, -1.5], [0.8, 0], [3, 4.5], [6, 6], [10, 6], [16, 6]], "dashed": True},
        ],
        "markers": [
            {"x": 2, "y": 0, "label": "甲光补偿点(2,0)"},
            {"x": 14, "y": 15, "label": "甲光饱和点"},
        ],
    }
    return {
        "stem": (
            f"【细胞代谢与曲线分析大题 · {module_id}】\n"
            "研究人员在适宜温度与 CO2 浓度下，测定了甲、乙两种植物净光合速率随光照强度的变化，结果如上图所示。\n\n"
            "请回答：\n"
            "(1) 当光照强度为 2 klx 时，植物甲的真正光合速率为__________（单位同纵轴）；此时其叶肉细胞中消耗 CO2 的场所是__________。\n"
            "(2) 若在果树林下间作套种，应优先选择植物__________，请结合图中光补偿点与光饱和点数据说明理由。\n"
            "(3) 光照强度超过 14 klx 后，限制植物甲净光合速率进一步提高的主要环境因素是__________。"
        ),
        "diagram_svg": render_diagram(spec),
        "solution": (
            "(1) 4（真正光合 = 净光合 0 + 呼吸速率 4 = 4）；叶绿体基质。\n"
            "(2) 乙。林下光照强度较弱，植物乙的光补偿点（0.8 klx）和光饱和点（6 klx）均明显低于植物甲，且呼吸消耗更低，在弱光下仍能积累较多有机物。\n"
            "(3) CO2 浓度（题干已给定适宜温度，且已达光饱和点）。"
        ),
        "answer": "4; 叶绿体基质; 乙; CO2浓度",
        "difficulty": difficulty,
        "verified": True,
    }


class GaokaoBiologyStore(CourseSubjectStore):
    """高考生物原生状态管理与 AI 索引/大题生成/长句因果链阅卷服务。"""

    course_id = "biology"
    legacy_filename = "gaokao_biology_state.json"

    def _default_state(self) -> dict[str, Any]:
        return {
            "active_module_id": "B04",
            "difficulty_target": 25,
            "novelty_target": 20,
            "module_targets": {},
            "basic_mode": False,
            "basic_coverage": {},
            "index_items": {},
            "memorized_ids": [],
            "exercises": {},
        }

    def _normalize_state(self, raw: dict[str, Any]) -> dict[str, Any]:
        base = self._default_state()
        if isinstance(raw, dict):
            base.update(copy.deepcopy(raw))
            restore_practice_state(base, raw)
        self._ensure_builtin_memory_cards(base)
        return base

    def _ensure_builtin_memory_cards(self, state: dict[str, Any]) -> None:
        idx_map = state.setdefault("index_items", {})
        for mod in GAOKAO_BIOLOGY_MODULES:
            mid = mod["id"]
            items = idx_map.setdefault(mid, [])
            existing_titles = {it.get("title") for it in items if isinstance(it, dict)}
            for i, tip in enumerate(mod.get("must_memorize") or [], 1):
                title = f"必背长句/概念边界 {i}"
                if title not in existing_titles:
                    items.append({
                        "id": f"bmem_{mid}_{i}",
                        "kind": "memory",
                        "title": title,
                        "summary": tip,
                        "pitfall": "高考生物长句表达重因果链与专业术语，切忌口语化跳步。",
                        "builtin": True,
                    })

    def get_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "B04").strip().upper()
        for m in GAOKAO_BIOLOGY_MODULES:
            if m["id"] == mid:
                return dict(m)
        return dict(GAOKAO_BIOLOGY_MODULES[0])

    def set_active_module(self, module_id: str) -> dict[str, Any]:
        with self._lock:
            mod = self.get_module(module_id)
            self._state["active_module_id"] = mod["id"]
            self._save()
            return mod

    def set_basic_mode(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._state["basic_mode"] = bool(enabled)
            self._save()
        return self.snapshot()

    def set_targets(self, *, difficulty: int | None = None, novelty: int | None = None, module_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            mid = self.get_module(module_id or self._state.get("active_module_id") or "B01")["id"]
            d, n = update_module_targets(self._state, mid, difficulty=difficulty, novelty=novelty)
            self._state["difficulty_target"] = d
            self._state["novelty_target"] = n
            self._save()
        return self.snapshot()

    def toggle_memorized(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            iid = str(item_id or "").strip()
            mem = list(self._state.get("memorized_ids") or [])
            if iid in mem:
                mem.remove(iid)
                memorized = False
            elif iid:
                mem.append(iid)
                memorized = True
            else:
                memorized = False
            self._state["memorized_ids"] = mem
            self._save()
            return {"item_id": iid, "memorized": memorized}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            active_id = self._state.get("active_module_id") or "B04"
            mem_set = set(self._state.get("memorized_ids") or [])
            modules = []
            for m in GAOKAO_BIOLOGY_MODULES:
                mid = m["id"]
                items = list((self._state.get("index_items") or {}).get(mid) or [])
                exs = list((self._state.get("exercises") or {}).get(mid) or [])
                mem_total = sum(1 for it in items if it.get("kind") == "memory")
                mem_done = sum(1 for it in items if it.get("kind") == "memory" and it.get("id") in mem_set)
                modules.append({
                    **m,
                    "index_count": len(items),
                    "exercise_count": len(exs),
                    "done_count": sum(1 for e in exs if e.get("teacher_confirmed") or e.get("status") in ("passed", "evaluated")),
                    "memory_total": mem_total,
                    "memory_done": mem_done,
                })
            cur_d, cur_n = module_targets(self._state, active_id)
            cur_exs = list((self._state.get("exercises") or {}).get(active_id) or [])
            return {
                "active_module_id": active_id,
                "selected_module": active_id,
                "active_module": self.get_module(active_id),
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": modules,
                "index_items": copy.deepcopy((self._state.get("index_items") or {}).get(active_id) or []),
                "memorized_ids": list(mem_set),
                "exercises": copy.deepcopy(cur_exs),
                "current_exercise": copy.deepcopy(cur_exs[0]) if cur_exs else None,
                "exercise_queue": copy.deepcopy((self._state.get("exercise_queue") or {}).get(active_id) or []),
            }

    def generate_index(self, ai_store: Any, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mod = self.get_module(module_id)
        mid = mod["id"]
        prompt = (
            f"请为高考生物模块 {mid}《{mod['name']}》（范围：{mod['scope']}）生成结构化知识与长句表达模型索引。\n"
            f"【2026新高考教研重点】{mod.get('teaching_focus', '')}\n"
            "仅输出含 items 数组的 JSON 对象，数组每项包含字段：kind（'knowledge' 或 'technique'）、title、summary、pitfall。"
            "生成 4 条核心概念边界 + 4 条实验探究/长句因果表达模型。"
        )
        items: list[dict[str, Any]] = []
        used_model = "local-fallback"
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                raw_text = call_model_text(
                    prof,
                    "你是中国新高考生物特级教研员，严谨准确，仅输出含 items 数组的合法 JSON 对象。",
                    [{"role": "user", "content": prompt}],
                    json_output=True,
                )
                used_model = str(prof.get("model") or prof.get("label") or "ai")
                parsed = extract_index_items(raw_text)
                if parsed:
                    for idx, it in enumerate(parsed[:12]):
                        if isinstance(it, dict) and str(it.get("title") or "").strip():
                            items.append({
                                "id": f"bidx_{mid}_{idx + 1}",
                                "kind": "technique" if str(it.get("kind")) == "technique" else "knowledge",
                                "title": str(it.get("title")).strip(),
                                "summary": str(it.get("summary") or "").strip(),
                                "pitfall": str(it.get("pitfall") or "").strip(),
                            })
            except Exception:
                pass
        with self._lock:
            existing = list((self._state.get("index_items") or {}).get(mid) or [])
            memory_cards = [it for it in existing if it.get("kind") == "memory"]
            if not items:
                # 生成失败时保留已有索引，避免用本地兜底内容覆盖学习进度。
                if any(it.get("kind") != "memory" for it in existing):
                    return {"module_id": mid, "items": copy.deepcopy(existing), "model": "cached"}
                used_model = "local-fallback"
                items = [
                    {
                        "id": f"bidx_{mid}_k1",
                        "kind": "knowledge",
                        "title": f"{mod['name']}核心概念脉络",
                        "summary": mod["scope"],
                        "pitfall": mod.get("teaching_focus") or "注意区分概念边界与实验自变量/因变量。",
                    },
                    {
                        "id": f"bidx_{mid}_t1",
                        "kind": "technique",
                        "title": "长句因果链答题范式",
                        "summary": "按「题干条件/处理 → 分子或细胞机制变化 → 宏观表型/实验结果」三段式连贯作答。",
                        "pitfall": "避免口语化或漏掉中间关键因果环节。",
                    },
                ]
            self._state.setdefault("index_items", {})[mid] = memory_cards + items
            self._save()
            return {"module_id": mid, "items": memory_cards + items, "model": used_model}

    def generate_exercise(self, ai_store: Any, module_id: str, difficulty: str = "standard", focus: str = "", *, profile: dict | None = None, keep_current: bool = False, question_prompt: str = "") -> dict[str, Any]:
        question_prompt = clean_question_prompt(question_prompt)
        mod = self.get_module(module_id)
        mid = mod["id"]
        with self._lock:
            basic_mode = bool(self._state.get("basic_mode", False))
            mod_d, mod_n = module_targets(self._state, mid)
            eff_diff = min(35, mod_d) if basic_mode else mod_d
            eff_nov = min(25, mod_n) if basic_mode else mod_n
        diff_label = "基础模式（紧扣必背长句与概念边界，难度≤35、创新度≤25）" if basic_mode else f"自适应标准（难度 {eff_diff}/100，创新度 {eff_nov}/100）"
        basic_target_id = ""
        if basic_mode:
            with self._lock:
                mod_items = list((self._state.get("index_items") or {}).get(mid) or [])
                cov = planned_coverage(self._state, mid)
            basic_target_id, target_text, cov_done, cov_total = pick_next_basic_item(mod_items, cov)
            if target_text:
                focus = (focus + "\n" if focus else "") + (
                    f"【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】"
                    f"本题必须优先考查以下尚未充分练习的基础条目，禁止复杂压轴情境：{target_text}"
                )
        prompt = (
            f"请为高考生物模块 {mid}《{mod['name']}》命制 1 道「{diff_label}」。\n"
            f"【课标范围】{mod['scope']}\n"
            f"【2026新高考教研重点】{mod.get('teaching_focus', '')}\n"
            f"{format_axis_rubric(eff_diff, eff_nov, basic_mode=basic_mode)}\n"
            + (f"【指定聚焦】{focus}\n" if focus else "")
            + "【配图规则（重要）】生物题严禁强行画写实细胞/解剖图；请将题干中的实验证据抽象为以下 5 种高保真结构化图表之一放在 diagram_spec 字段：\n"
            "1) `xy_plot`（光合/呼吸/种群/电位曲线）；\n"
            "2) `bar_chart`（多组对照实验柱状图：`{type:'bar_chart',title,y_label,bars:[{label,value}]}`）；\n"
            "3) `gel_electrophoresis`（PCR 电泳条带图：`{type:'gel_electrophoresis',title,band_labels:[...],lanes:[{name,bands:[0,1]}]}`）；\n"
            "4) `pedigree`（遗传系谱图：`{type:'pedigree',title,generations:[[{id,sex:'M'|'F',affected:true|false,carrier?:true|false,parents?:[p1,p2]}]],couples?:[[p1,p2]]}`）；\n"
            "5) `flow_scheme`（信号通路/代谢途径/基因工程流程图）。\n"
            "同时必须包含至少 1 问长句因果表述或实验设计题。\n"
            "仅输出 JSON 对象，包含字段：stem、diagram_spec、solution（含长句采分关键词）、answer。"
        )
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if not prof:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        with self._lock:
            dedup_hint = practice_hint(self._state, mid, question_prompt)
        raw_text = call_model_text(
            prof,
            "你是中国新高考生物命题专家，擅长真实科研情境、结构化实验图表与长句因果链命题。仅输出合法 JSON 对象。",
            [{"role": "user", "content": prompt + dedup_hint + "\n\n" + EXERCISE_JSON_RULE}],
            json_output=True,
        )
        used_model = str(prof.get("model") or prof.get("label") or "ai")
        parsed = _extract_json(raw_text)
        ans_text = exercise_answer(parsed)
        try:
            qmeta = question_metadata(parsed)
        except ValueError as exc:
            raise RuntimeError(f"模型返回题型属性无效：{exc}") from exc
        if not (ans_text and str(parsed.get("stem") or "").strip() and str(parsed.get("solution") or "").strip()):
            raise RuntimeError("模型返回内容无法解析为合法的生物题目 JSON，请重试。")
        ex_data = {
            "stem": str(parsed.get("stem")).strip(),
            "diagram_svg": render_diagram(parsed.get("diagram_spec"), str(parsed.get("diagram_svg") or "")),
            "solution": str(parsed.get("solution")).strip(),
            "answer": ans_text,
            "expected_answer": ans_text,
            "difficulty": eff_diff,
            "novelty": eff_nov,
            "difficulty_level": difficulty,
            "verified": False,
            **qmeta,
            "source": "ai",
            "disputed": False,
            "teacher_confirmed": False,
        }
        item = {
            "id": f"bio_ex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "created_at": _now_iso(),
            "model": used_model,
            "status": "open",
            "basic_mode": basic_mode,
            "basic_target_id": basic_target_id,
            "question_prompt": question_prompt,
            "user_answer": "",
            "process_feedback": "",
            **ex_data,
        }
        with self._lock:
            cur_list = self._state.setdefault("exercises", {}).setdefault(mid, [])
            if keep_current and cur_list and isinstance(cur_list[0], dict) and cur_list[0].get("stem"):
                self._state.setdefault("exercise_queue", {}).setdefault(mid, []).append(item)
            else:
                cur_list.insert(0, item)
                self._state["exercises"][mid] = cur_list[:30]
            remember_exercise(self._state, item)
            self._save()
            return copy.deepcopy(item)

    def next_exercise(self, module_id: str) -> dict[str, Any] | None:
        """从待练队列取出下一题并设为当前题；队列为空时返回 None。"""
        mid = self.get_module(module_id)["id"]
        with self._lock:
            q = self._state.setdefault("exercise_queue", {}).setdefault(mid, [])
            if not q:
                return None
            next_ex = q.pop(0)
            cur_list = self._state.setdefault("exercises", {}).setdefault(mid, [])
            cur_list.insert(0, next_ex)
            self._state["exercises"][mid] = cur_list[:30]
            self._save()
            return copy.deepcopy(next_ex)

    def confirm_exercise(self, module_id: str, exercise_id: str = "") -> dict[str, Any] | None:
        """持久化标记当前题已由教师确认通过，便于沉浸刷题切回后恢复「下一题」按钮。"""
        mid = self.get_module(module_id)["id"]
        with self._lock:
            cur_list = (self._state.get("exercises") or {}).get(mid) or []
            if not cur_list or not isinstance(cur_list[0], dict):
                return None
            ex = cur_list[0]
            if exercise_id and str(ex.get("id") or "") != str(exercise_id):
                return None
            record_practice_result(self._state, mid, ex, True)
            ex["teacher_confirmed"] = True
            self._save()
            return copy.deepcopy(ex)

    def dispute_exercise(self, module_id: str) -> dict[str, Any]:
        """标记当前题目存在异议。"""
        mid = self.get_module(module_id)["id"]
        with self._lock:
            cur_list = (self._state.get("exercises") or {}).get(mid) or []
            if not cur_list or not isinstance(cur_list[0], dict):
                raise ValueError("当前模块没有可标记异议的题目。")
            ex = cur_list[0]
            ex["disputed"] = True
            self._save()
            return copy.deepcopy(ex)

    def submit_attempt(self, ai_store: Any, module_id: str, exercise_id: str, user_answer: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = list((self._state.get("exercises") or {}).get(mid) or [])
            target = next((e for e in exs if e.get("id") == exercise_id), None)
            if not target:
                raise ValueError(f"未找到生物题目：{exercise_id}")
        ans = (user_answer or "").strip()
        if not ans:
            raise ValueError("作答内容不能为空")
        feedback = ""
        passed = False
        prof = profile or (ai_store.resolve_role_profile("evaluator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                raw_fb = call_model_text(
                    prof,
                    (
                        "你是严谨的新高考生物阅卷老师，重点审查：① 专业术语是否规范（无错别字、不口语化）；"
                        "② 长句因果逻辑链是否完整（不跳步）；③ 实验设计是否满足对照与单一变量原则。"
                        "先在第一行给出结论（PASS 或 NEEDS_WORK），再逐问列出采分关键词与修改示范。"
                    ),
                    [{
                        "role": "user",
                        "content": (
                            f"题目：{question_text(target)}\n\n"
                            f"参考答案：{target.get('answer')}\n"
                            f"参考解析：{target.get('solution')}\n\n"
                            f"学生作答：{ans}"
                        ),
                    }],
                ).strip()
                verdict, feedback = parse_eval_verdict(raw_fb)
                if verdict is not None:
                    passed = verdict
                else:
                    ref = exercise_answer(target)
                    passed = bool(ref and norm_objective_answer(ans) == norm_objective_answer(ref))
            except Exception:
                feedback = ""
        if not feedback:
            ref = exercise_answer(target)
            passed = bool(ref and norm_objective_answer(ans) == norm_objective_answer(ref))
            feedback = "已与参考答案完成本地比对，请对照下方参考解析核对长句采分关键词（配置 AI 模型后可启用因果链逐问阅卷）。"
        with self._lock:
            for e in self._state.get("exercises", {}).get(mid, []):
                if e.get("id") == exercise_id:
                    record_practice_result(self._state, mid, e, passed)
                    e["user_answer"] = ans
                    e["process_feedback"] = feedback
                    e["status"] = "passed" if passed else "evaluated"
                    e["evaluated_at"] = _now_iso()
                    self._save()
                    return copy.deepcopy(e)
        raise ValueError(f"题目状态更新失败：{exercise_id}")
