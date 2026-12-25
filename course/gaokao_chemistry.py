# -*- coding: utf-8 -*-
"""高考化学原生课程模块：课标 H01–H12 目录、教研参考基线、必背核心规律/方程式口诀、双轴练题与过程评估。"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from ai_assist.quality import practice_profile
from .course_ai import call_model_text
from .diagram_renderer import render_diagram
from .gaokao_rubric import (
    EXERCISE_JSON_RULE, EXERCISE_JSON_RULE_NO_SOLUTION, GENERATOR_SKIP_SOLUTION_HINT,
    exercise_answer, question_metadata, extract_index_items, extract_json_object,
    format_axis_rubric,
    clean_question_prompt, question_text,
    norm_objective_answer, parse_eval_verdict,
    planned_coverage, practice_hint, record_practice_result, remember_exercise, restore_practice_state,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .competency_framework import extract_competency_evidence
from .gaokao_base import GaokaoListSubjectStore, guard_submission


# 依据《普通高中化学课程标准（2017年版2020年修订）》必修1-2 + 选择性必修1-3 + 2026 新高考化学命题趋势
GAOKAO_CHEMISTRY_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "H01",
        "name": "物质的量、阿伏加德罗常数与化学计量",
        "scope": "物质的量、摩尔质量、气体摩尔体积、阿伏加德罗常数 NA 陷阱辨析、溶液配制与浓度换算",
        "prerequisites": [],
        "teaching_focus": "重点规避 NA 判断常见陷阱（标况下非气体如 H2O/SO3/HF/CCl4、弱电解质水解、可逆反应、隐含电子转移数）。",
        "must_memorize": [
            "标况（0℃、101 kPa）非气体高频坑：H2O、SO3、HF、CCl4、CHCl3、苯、己烷、乙醇、Br2 均非气态",
            "电子转移高频坑：1 mol Cl2 与水/NaOH 歧化转移 1 mol e-；1 mol Na2O2 与 H2O/CO2 反应转移 1 mol e-；1 mol Fe 与 Cl2 反应转移 3 mol e-、与 S/I2 反应转移 2 mol e-",
            "溶液粒子数陷阱：未给溶液体积无法算粒子数；弱酸/弱碱盐（如 Na2CO3、FeCl3、CH3COONa）必须考虑水解",
        ],
    },
    {
        "id": "H02",
        "name": "离子反应与氧化还原反应",
        "scope": "离子方程式正误判断与陌生氧化还原配平、离子共存、电子守恒与定量滴定计算",
        "prerequisites": ["H01"],
        "teaching_focus": "强调陌生情境下的氧化还原离子方程式书写（介质酸碱性配 H+/OH- 与 H2O）、得失电子守恒与量比型离子方程式。",
        "must_memorize": [
            "量比型离子方程配平口诀：「以少定 1，以多补齐」——少量物质计量数定为 1，按其组成完全反应",
            "氧化还原配平四步：标变价 → 电子守恒配氧化剂/还原剂 → 结合介质（酸性补 H+、碱性补 OH-）配电荷守恒 → 补 H2O 配原子守恒",
            "强氧化/还原不共存高频对：MnO4-(H+)/Cr2O7^2-(H+)/NO3-(H+)/ClO- 与 Fe2+/I-/S2-/SO3^2- 均不能大量共存",
        ],
    },
    {
        "id": "H03",
        "name": "元素化合物与无机化工流程",
        "scope": "Na/Al/Fe/Cu/Si/Cl/S/N 核心转化、浸出/除杂/调pH/氧化还原/结晶/循环利用等工业流程综合分析",
        "prerequisites": ["H02"],
        "teaching_focus": "紧扣 2026 新高考化工流程大题：原料预处理目的、调 pH 除杂的 Ksp 定量计算、陌生流程方程式书写、绿色循环与产率计算。",
        "must_memorize": [
            "预处理提速率口诀：粉碎增大接触面积、适当升温、适当增大酸/碱浓度、搅拌、延长浸取时间",
            "除杂调 pH 原则：加入含目标阳离子/阴离子的氧化物/氢氧化物/碳酸盐（不引入新杂质），使杂质离子 c ≤ 10^-5 mol/L 且目标离子不沉淀",
            "结晶方式选择：溶解度随温度变化大（如 KNO3）→ 蒸发浓缩、冷却结晶；溶解度变化小（如 NaCl）→ 蒸发结晶、趁热过滤；易水解/带结晶水（如 FeCl3·6H2O）→ HCl 气流中低温蒸发",
        ],
    },
    {
        "id": "H04",
        "name": "物质结构与元素周期律",
        "scope": "原子结构与核外电子排布、电离能与电负性、杂化轨道与 VSEPR 构型、氢键与配位键、晶胞密度与配位数计算",
        "prerequisites": ["H01"],
        "teaching_focus": "2026 高考高频融合点：将结构化学融入原理与流程题，重点考查价层电子排布、I1 反常（ⅡA>ⅢA、ⅤA>ⅥA）、配合物配位数及晶胞参数换算。",
        "must_memorize": [
            "第一电离能同周期反常：Be > B、Mg > Al（ns2 全满）；N > O、P > S（np3 半满）",
            "基态原子特殊电子排布：Cr [Ar]3d5 4s1；Cu [Ar]3d10 4s1",
            "晶胞密度公式：ρ = (Z · M) / (NA · V_晶胞)，注意 1 pm = 10^-10 cm，体积换算系数为 10^-30 cm3",
        ],
    },
    {
        "id": "H05",
        "name": "化学反应热与盖斯定律",
        "scope": "焓变 ΔH 符号与单位、燃烧热与中和热、键能估算 ΔH、盖斯定律与多步反应能量-历程图",
        "prerequisites": ["H01"],
        "teaching_focus": "重点考查能量-反应历程图（决速步为最大能垒/活化能步）、键能算 ΔH = 反应物总键能 - 生成物总键能、盖斯定律热化学方程式书写（必须带状态与 +/- 号）。",
        "must_memorize": [
            "热化学方程式必查三项：物质聚集状态（s/l/g/aq）、ΔH 正负号（放热为负、吸热为正，+ 号不可省）、计量数与 ΔH 成正比",
            "键能算焓变：ΔH = ΣE(反应物断键) - ΣE(生成物成键)；总能量算焓变：ΔH = E(生成物) - E(反应物)",
            "反应历程图决速步：多步基元反应中活化能（能垒 Ea）最大的一步决定总反应速率",
        ],
    },
    {
        "id": "H06",
        "name": "化学反应速率与化学平衡（原理大题核心）",
        "scope": "速率方程与活化能、化学平衡移动、分压平衡常数 Kp / 浓度平衡常数 Kc、多重平衡计算与转化率-T/p 图像",
        "prerequisites": ["H05"],
        "teaching_focus": "2026 新高考反应原理大题（CO2 转化、高纯硅制备、合成氨等）：聚焦三段式+分压 Kp 精确计算、竞争反应选择性分析、催化剂不影响平衡转化率与动力学/热力学控制区分。",
        "must_memorize": [
            "分压平衡常数 Kp：p(B) = p_总 · x(B)（x 为气体物质的量分数）；仅温度改变 K，压强与催化剂不改变 K",
            "图像判断口诀：「先拐先平数值大」（先达平衡对应温度高或压强大）；「定一议二」分析 T/p 双变量曲线",
            "未达平衡与平衡态区分：催化剂不改变平衡转化率，若某点在同温下转化率低于另一催化剂对应点，说明该点尚未达到平衡（受动力学控制）",
            "竞争反应选择性调控：升高温度利于吸热反应（或活化能大的反应）；选用高选择性催化剂可降低目标路径活化能",
        ],
    },
    {
        "id": "H07",
        "name": "水溶液中的离子反应与平衡",
        "scope": "弱电解质电离平衡、水的电离与 pH、盐类水解、三大守恒（电荷/物料/质子）、酸碱滴定与分布系数/对数图像、沉淀溶解平衡 Ksp",
        "prerequisites": ["H06"],
        "teaching_focus": "强化分布系数 δ-pH 曲线（交点 pH = pKa）、pM-pX 沉淀溶解曲线分析，以及三大守恒与离子浓度大小比较。",
        "must_memorize": [
            "分布系数交点结论：一元弱酸 δ(HA) = δ(A-) 时，Ka = c(H+)，即 pKa = pH；二元酸两个交点分别对应 pKa1、pKa2",
            "电荷守恒：所有阳离子电荷总浓度 = 所有阴离子电荷总浓度（注意多价离子乘以电荷数）",
            "沉淀转化：难溶物可向更难溶物转化（Ksp 小），但高浓度沉淀剂也可使 Ksp 稍大的沉淀向稍小的反向转化，核心判据永远是 Q 与 Ksp 的比值",
        ],
    },
    {
        "id": "H08",
        "name": "电化学基础与新型电池/电解池",
        "scope": "原电池与电解池工作原理、离子交换膜（质子/阳离子/阴离子/双极膜）、陌生电极反应书写与电子/法拉第定量计算",
        "prerequisites": ["H02", "H07"],
        "teaching_focus": "聚焦新型储能电池、电有机合成、CO2 电催化还原与双极膜电解池：抓电子流向、阴阳离子迁移方向与介质匹配配平电极反应。",
        "must_memorize": [
            "极性判断口诀：原电池「负氧正还」，阳离子移向正极；电解池「阳氧阴还」，阳离子移向阴极",
            "双极膜（BPM）作用：在反向偏压下将水解离为 H+ 和 OH-，分别向阴极室和阳极室定向迁移",
            "电极反应配平：先写主反应物与产物 → 配电子数 → 依据电解质环境（酸性补 H+/H2O、碱性补 OH-/H2O、熔融碳酸盐补 CO3^2-/CO2）配电荷与原子",
        ],
    },
    {
        "id": "H09",
        "name": "化学实验基础与综合探究",
        "scope": "仪器使用与安全、分离提纯（蒸馏/萃取/重结晶/减压过滤）、气体制备与防倒吸、滴定分析与数字化传感器实验探究",
        "prerequisites": ["H02", "H03"],
        "teaching_focus": "紧扣 2026 新高考实验大题：从验证性转向探究性/定量实验，考查装置作用、条件控制原因、滴定终点现象与误差分析、实验方案评价。",
        "must_memorize": [
            "滴定终点标准表述：「当滴入最后半滴标准液时，溶液由 X 色变为 Y 色，且半分钟内不恢复原色」",
            "防倒吸与防氧化：极易溶气体（NH3/HCl）用倒置漏斗/球形干燥管/CCl4 隔离；易氧化实验先通 N2/Ar 排尽装置内空气",
            "洗涤沉淀操作：「向漏斗中注入蒸馏水（或乙醇）至浸没沉淀，待液体自然流下后，重复操作 2~3 次」",
        ],
    },
    {
        "id": "H10",
        "name": "有机化学基础与官能团转化",
        "scope": "烃与烃的衍生物（卤代烃、醇、酚、醛、酮、羧酸、酯、胺、酰胺）、有机反应类型与特征条件、官能团保护策略",
        "prerequisites": ["H04"],
        "teaching_focus": "夯实官能团互变网络与特征反应条件，理解羟基/氨基/醛基在氧化或取代前的保护与脱保护逻辑。",
        "must_memorize": [
            "卤代烃条件区分：NaOH 水溶液/加热 → 水解取代得醇；NaOH 醇溶液/加热 → 消去得烯",
            "氧化特征试剂：新制 Cu(OH)2 或银氨溶液氧化醛基（不影响碳碳双键）；酸性 KMnO4 氧化双键/苯环侧链 α-H",
            "成环/缩聚高频反应：二元醇+二元酸缩聚得聚酯；羟基酸自缩聚；氨基酸成肽/酰胺键",
        ],
    },
    {
        "id": "H11",
        "name": "有机推断与逆合成路线设计（有机大题核心）",
        "scope": "分子式与不饱和度 Ω、信息反应迁移（羟醛缩合/D-A 反应/格氏试剂/付克烷基化/傅-克酰基化）、限定条件同分异构体计数、逆合成路线设计",
        "prerequisites": ["H10"],
        "teaching_focus": "2026 新高考有机大题（药物/医学示踪剂合成）：强化「碳骨架对比+已知信息切片+不饱和度核算」、限定同分异构体系统枚举（不重不漏）与简明合成路线设计。",
        "must_memorize": [
            "不饱和度公式：Ω = (2C + 2 + N - H - X) / 2（苯环 Ω = 4，双键/羰基/环 Ω = 1，三键/氰基 Ω = 2）",
            "限定同分异构体防漏步骤：算 Ω → 定核心官能团（如能发生银镜反应含 -CHO 或甲酸酯，遇 FeCl3 显色含酚羟基）→ 定苯环取代基组合 → 按「定二移一」数位置异构 → 核对等效氢（核磁共振氢谱峰数与面积比）",
            "逆合成分析三问：目标分子比原料多了几个碳（碳链增长：羟醛缩合/格氏试剂/氰基水解）？官能团位置怎么移（消去-加成）？哪些易反应基团需要先保护？",
        ],
    },
    {
        "id": "H12",
        "name": "生物大分子、合成高分子与化学与社会",
        "scope": "糖类/油脂/蛋白质与核酸性质、加聚与缩聚单体的逆推、绿色化学、碳中和与新材料",
        "prerequisites": ["H10"],
        "teaching_focus": "聚焦高分子单体逆推（弯箭头断键法）及碳中和、新能源、医药材料等高频情境题的化学原理还原。",
        "must_memorize": [
            "加聚产物推单体：「凡双键，四个碳；无双键，两个碳」——主链全碳时两碳一断，遇双键四碳一断并单双键互换",
            "缩聚产物推单体：见酯基（-COO-）断 C-O 键，羰基补 -OH、氧补 -H；见酰胺基（-CONH-）断 C-N 键，羰基补 -OH、氮补 -H",
        ],
    },
)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> Any:
    return extract_json_object(text)


class GaokaoChemistryStore(GaokaoListSubjectStore):
    """高考化学原生状态管理与 AI 索引/大题生成/评估服务。"""

    course_id = "chemistry"
    legacy_filename = "gaokao_chemistry_state.json"
    modules_tuple = GAOKAO_CHEMISTRY_MODULES
    default_module_id = "H06"
    subject_label = "高考化学"
    memory_id_prefix = "mem"
    memory_title_prefix = "必背规律"
    memory_pitfall = "高考高频易错点，建议结合真题大题条件反复核对。"
    not_found_label = "化学题目"

    def generate_index(self, ai_store: Any, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mod = self.get_module(module_id)
        mid = mod["id"]
        prompt = (
            f"请为高考化学模块 {mid}《{mod['name']}》（范围：{mod['scope']}）按「由浅入深、前后衔接的连续课时」顺序生成结构化课程大纲。\n"
            f"【2026新高考教研重点】{mod.get('teaching_focus', '')}\n"
            "仅输出含 items 数组的 JSON 对象，数组每项包含字段：kind（'knowledge' 或 'technique'）、title、goal（本节学完能掌握什么，15-30字）、summary、pitfall。"
            "按教学推进顺序生成 3–4 条核心概念与反应原理 + 3–4 条高频大题解题模型/易错规避技巧。"
            "化学式与公式请使用标准 LaTeX（如 $CO_2$、$\\Delta H$、$K_p$）。"
        )
        items: list[dict[str, Any]] = []
        used_model = "local-fallback"
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                raw_text = call_model_text(
                    prof,
                    "你是中国新高考化学特级教研员，严谨准确，仅输出含 items 数组的合法 JSON 对象。",
                    [{"role": "user", "content": prompt}],
                    json_output=True,
                )
                used_model = str(prof.get("model") or prof.get("label") or "ai")
                parsed = extract_index_items(raw_text)
                if parsed:
                    for idx, it in enumerate(parsed[:12]):
                        if isinstance(it, dict) and str(it.get("title") or "").strip():
                            items.append({
                                "id": f"idx_{mid}_{idx + 1}",
                                "kind": "technique" if str(it.get("kind")) == "technique" else "knowledge",
                                "title": str(it.get("title")).strip(),
                                "goal": str(it.get("goal") or "").strip()[:160],
                                "summary": str(it.get("summary") or "").strip(),
                                "pitfall": str(it.get("pitfall") or "").strip(),
                            })
                else:
                    used_model = "parse-error"
            except Exception as exc:
                used_model = f"error:{exc}"
        with self._lock:
            existing = list((self._state.get("index_items") or {}).get(mid) or [])
            memory_cards = [it for it in existing if it.get("kind") == "memory"]
            err_msg = ""
            if not items:
                err_msg = used_model[6:] if used_model.startswith("error:") else ("模型返回内容无法解析为课表条目" if used_model == "parse-error" else "")
                # 生成失败时保留已有非兜底索引，避免用本地兜底内容覆盖学习进度；兜底条目不阻断下次 AI 重试。
                if any(it.get("kind") != "memory" and not it.get("fallback") for it in existing):
                    return {"module_id": mid, "items": copy.deepcopy(existing), "model": "cached", "ai_error": err_msg}
                used_model = "local-fallback"
                items = [
                    {
                        "id": f"idx_{mid}_k1",
                        "kind": "knowledge",
                        "fallback": True,
                        "title": f"{mod['name']}核心原理脉络",
                        "summary": mod["scope"],
                        "pitfall": mod.get("teaching_focus") or "审题时注意状态符号、介质条件与有效数字要求。",
                    },
                    {
                        "id": f"idx_{mid}_t1",
                        "kind": "technique",
                        "fallback": True,
                        "title": "情境拆解与规范踩分法",
                        "summary": "先标出核心反应与守恒关系，再按「条件→原理→定量/结论」分点作答。",
                        "pitfall": "避免只写结论不写原理依据，或漏写单位、正负号与反应条件。",
                    },
                ]
            self._reset_progress_for_changed_lessons_unlocked(mid, existing, memory_cards + items)
            self._state.setdefault("index_items", {})[mid] = memory_cards + items
            self._save()
            res = {"module_id": mid, "items": memory_cards + items, "model": used_model}
            if err_msg:
                res["ai_error"] = err_msg
            return res

    def generate_exercise(self, ai_store: Any, module_id: str, difficulty: str = "standard", focus: str = "", *, profile: dict | None = None, image_gen_profile: dict | None = None, keep_current: bool = False, question_prompt: str = "", competency_prompt: str = "", learner_context: str = "", generate_solution: bool = True) -> dict[str, Any]:
        question_prompt = clean_question_prompt(question_prompt)
        mod = self.get_module(module_id)
        mid = mod["id"]
        with self._lock:
            basic_mode = bool(self._state.get("basic_mode", False))
            mod_d, mod_n = module_targets(self._state, mid)
            eff_diff = min(35, mod_d) if basic_mode else mod_d
            eff_nov = min(25, mod_n) if basic_mode else mod_n
        diff_label = "基础模式（紧扣必背基础清单，难度≤35、创新度≤25）" if basic_mode else f"自适应标准（难度 {eff_diff}/100，创新度 {eff_nov}/100）"
        basic_target_id = ""
        if basic_mode:
            with self._lock:
                mod_items = list((self._state.get("index_items") or {}).get(mid) or [])
                cov = planned_coverage(self._state, mid)
            pref_ids = self.completed_lesson_item_ids(mid)
            basic_target_id, target_text, cov_done, cov_total = pick_next_basic_item(mod_items, cov, preferred_ids=pref_ids)
            if target_text:
                focus = (focus + "\n" if focus else "") + (
                    f"【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】"
                    f"本题必须优先考查以下尚未充分练习的基础条目，禁止偏难怪或复杂压轴：{target_text}"
                )
        extra_req = ""
        if mid == "H06":
            extra_req = (
                "必须是一道完整的高考化学反应原理与化学平衡综合大题（包含 3-4 个递进小问）："
                "涵盖真实工业/双碳情境、盖斯定律或焓变计算、平衡移动/图像趋势/催化剂与动力学分析、三段式与分压平衡常数 $K_p$（或 $K_c$）定量计算。\n"
            )
        elif mid == "H11":
            extra_req = (
                "必须是一道完整的高考有机推断与逆合成综合大题（包含 4 个递进小问）："
                "涵盖清晰的多步合成路线（用文字箭头标出各步试剂与条件）、至少 1 条陌生信息反应、分子式/官能团/反应类型与化学方程式书写、"
                "限定条件同分异构体计数、以及 2-3 步目标产物逆合成路线设计。\n"
            )
        prompt = (
            f"请为高考化学模块 {mid}《{mod['name']}》命制 1 道「{diff_label}」。\n"
            f"【课标范围】{mod['scope']}\n"
            f"【2026新高考教研重点】{mod.get('teaching_focus', '')}\n"
            f"{format_axis_rubric(eff_diff, eff_nov, basic_mode=basic_mode)}\n"
            f"{extra_req}"
            + (f"【指定聚焦】{focus}\n" if focus else "")
            + "【规范要求】化学式、反应热、平衡常数、结构简式请规范使用 LaTeX（如 $CO_2$、$\\Delta H$、$K_p$、$\\rightleftharpoons$）；"
            "所有定量数据必须自洽可精确求解。\n"
            + (
            "仅输出 JSON 对象，包含字段：stem（完整题干与小问）、diagram_spec（强烈推荐！用结构化 JSON 描述配图，支持 type='xy_plot'（含 title/x_label/y_label/series:[{name,points:[[x,y],...]}]/markers:[{x,y,label}]，用于平衡曲线/滴定曲线/反应历程能量图）、type='flow_scheme'（含 title/steps:[{label,sub,next_top,next_bottom,highlight}]，用于有机合成路线/化工流程）、type='chemical_structure'（atoms:[{id,element,x,y,label}], bonds:[{from,to,order,stereo}]，用于结构简式/键线式）、type='lab_apparatus'（elements:[{type:'test_tube'|'flask'|'beaker'|'condenser'|'dropping_funnel'|'gas_jar'|'trough'|'funnel'|'burette'|'stand'|'delivery_tube',...}]，用于实验装置））、diagram_svg（可选兜底，若需特殊键线式可附干净 inline SVG）、solution（分小问详细采分点解析与计算步骤）、answer（精简核对答案）。"
                if generate_solution else
                "仅输出 JSON 对象，包含字段：stem（完整题干与小问）、diagram_spec（强烈推荐！用结构化 JSON 描述配图，支持 type='xy_plot'（含 title/x_label/y_label/series:[{name,points:[[x,y],...]}]/markers:[{x,y,label}]，用于平衡曲线/滴定曲线/反应历程能量图）或 type='flow_scheme'（含 title/steps:[{label,sub,next_top,next_bottom,highlight}]，用于有机合成路线/化工流程））、diagram_svg（可选兜底，若需特殊键线式可附干净 inline SVG）、answer（精简核对答案）；不要输出 solution，检验模型将独立解题并生成解析。"
            )
        )
        from .question_images import materialize_question_image, question_image_prompt_instruction
        img_prof = image_gen_profile or (ai_store.resolve_role_profile("image_generator") if hasattr(ai_store, "resolve_role_profile") else None)
        img_note = question_image_prompt_instruction(bool(img_prof), has_diagram_tools=True)
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if not prof:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        with self._lock:
            dedup_hint = practice_hint(self._state, mid, question_prompt)
        user_data_ctx = self._compose_generation_learner_context(mid, learner_context, ai_store=ai_store)
        raw_text = call_model_text(
            practice_profile(prof, eff_diff, eff_nov),
            "你是中国新高考化学命题专家，所出大题情境真实、数据严密自洽、采分点清晰。仅输出合法 JSON 对象。"
            + ("" if generate_solution else GENERATOR_SKIP_SOLUTION_HINT),
            [{"role": "user", "content": prompt + dedup_hint + user_data_ctx + (f"\n\n{img_note}" if img_note else "") + (f"\n\n{competency_prompt.strip()}" if competency_prompt else "") + "\n\n" + (EXERCISE_JSON_RULE if generate_solution else EXERCISE_JSON_RULE_NO_SOLUTION)}],
            json_output=True,
        )
        used_model = str(prof.get("model") or prof.get("label") or "ai")
        parsed = _extract_json(raw_text)
        ans_text = exercise_answer(parsed)
        try:
            qmeta = question_metadata(parsed)
        except ValueError as exc:
            raise RuntimeError(f"模型返回题型属性无效：{exc}") from exc
        if not (ans_text and str(parsed.get("stem") or "").strip() and (generate_solution is False or str(parsed.get("solution") or "").strip())):
            raise RuntimeError("模型返回内容无法解析为合法的化学题目 JSON，请重试。")
        diagram_svg = render_diagram(parsed.get("diagram_spec"), str(parsed.get("diagram_svg") or ""))
        q_refs, q_fallback = materialize_question_image(
            parsed,
            diagram_svg=diagram_svg,
            image_gen_profile=img_prof,
            media_store=getattr(self, "_media_store", None),
            subject=self.course_id,
        )
        ex_data = {
            "stem": str(parsed.get("stem")).strip(),
            "diagram_svg": diagram_svg,
            "solution": str(parsed.get("solution") or "").strip() if generate_solution else "",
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
        if q_refs:
            ex_data["question_image_refs"] = q_refs
        elif q_fallback:
            ex_data["question_images"] = q_fallback
        item = {
            "id": f"chem_ex_{uuid.uuid4().hex[:10]}",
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
        if isinstance(parsed.get("assessment_plan"), list):
            item["assessment_plan"] = copy.deepcopy(parsed["assessment_plan"])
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

    @guard_submission
    def submit_attempt(
        self,
        ai_store: Any,
        module_id: str,
        exercise_id: str,
        user_answer: str = "",
        *,
        process: str = "",
        profile: dict | None = None,
        grading_competency_prompt: str = "",
        image_data_url: str | list[str] | None = None,
        image_data_urls: list[str] | tuple[str, ...] | None = None,
        image_meta: list[dict[str, Any]] | dict[str, Any] | None = None,
        image_refs: list[dict[str, Any]] | None = None,
        confirmed_transcription: str = "",
        secondary_profiles: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
        arbiter_profile: dict[str, Any] | None = None,
        is_retry: bool = False,
        prev_image_data_url: str | list[str] | None = None,
        prev_image_ref: dict[str, Any] | str | None = None,
        enhance: bool = False,
        prefer: str = "",
        upload_ms: int = 0,
    ) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = list((self._state.get("exercises") or {}).get(mid) or [])
            target = next((e for e in exs if e.get("id") == exercise_id), None)
            if not target:
                raise ValueError(f"未找到化学题目：{exercise_id}")
        ans = (user_answer or "").strip()
        prof = profile or (ai_store.resolve_role_profile("evaluator") if hasattr(ai_store, "resolve_role_profile") else None)
        g_proto = str((prof or {}).get("protocol") or "openai").strip().lower() or "openai"
        g_model = str((prof or {}).get("model") or "")
        img_pack = self._prepare_submission_inputs(
            image_data_url=image_data_url, image_data_urls=image_data_urls, image_meta=image_meta,
            image_refs=image_refs, prev_image_data_url=prev_image_data_url,
            prev_image_ref=prev_image_ref, enhance=enhance, prefer=prefer,
            protocol=g_proto, model=g_model,
        )
        has_images = bool(img_pack["urls"] or img_pack["hashes"])
        if not ans and not has_images:
            raise ValueError("请上传作答图片或填写作答内容")
        if has_images and not prof and not secondary_profiles:
            raise ValueError("图片作答需要配置支持视觉的阅卷模型，本次作答未计入结果。")
        submission_mode = ("image_with_text" if ans else "image_only") if has_images else "text_only"
        if has_images:
            from .vision_pipeline import grade_multimodal
            g_prof = practice_profile(prof, question=target, has_images=True, image_count=len(img_pack["urls"])) if prof else None
            prefer_note = self._prefer_note(img_pack.get("prefer", ""))
            comp_prompt_eff = str(grading_competency_prompt or "").strip()
            if prefer_note:
                comp_prompt_eff = f"{comp_prompt_eff}\n{prefer_note}".strip()
            q_urls, q_metas = self._load_exercise_question_images(target, protocol=g_proto, model=g_model)
            res = grade_multimodal(
                subject_id=self.course_id,
                question_text=question_text(target),
                expected_answer=str(target.get("answer") or target.get("expected_answer") or ""),
                solution=str(target.get("solution") or ""),
                user_answer=ans,
                user_process=str(process or ""),
                images=img_pack["urls"],
                image_metas=img_pack["metas"],
                image_hashes=img_pack["hashes"],
                question_images=q_urls or None,
                question_image_metas=q_metas or None,
                primary_profile=g_prof,
                secondary_profiles=secondary_profiles,
                arbiter_profile=arbiter_profile,
                competency_prompt=comp_prompt_eff,
                confirmed_transcription=confirmed_transcription,
                prev_images=img_pack["prev_urls"] or None,
            )
            if res["verdict"] in ("UNREADABLE", "CONFLICT", "QUESTION_INVALID") or res["passed"] is None:
                with self._lock:
                    for e in self._state.get("exercises", {}).get(mid, []):
                        if e.get("id") == exercise_id:
                            return self._persist_pending_vision_unlocked(
                                e, res, submission_mode=submission_mode,
                                img_pack=img_pack, upload_ms=upload_ms,
                                is_retry=is_retry, is_list_style=True,
                            )
                raise ValueError(f"题目状态更新失败：{exercise_id}")
            passed = bool(res["passed"])
            feedback = str(res.get("feedback") or "")
            comp_evidence = extract_competency_evidence(res.get("raw") or "") if grading_competency_prompt else []
            fp = f"{ans}\u241f{str(process or '').strip()}\u241f{','.join(img_pack['hashes'])}"
            with self._lock:
                for e in self._state.get("exercises", {}).get(mid, []):
                    if e.get("id") == exercise_id:
                        was_evaluated = bool(e.get("evaluated_at")) and not is_retry
                        self._apply_vision_fields(e, res, submission_mode=submission_mode, img_pack=img_pack, upload_ms=upload_ms, is_retry=is_retry)
                        if not was_evaluated and not e.get("disputed"):
                            record_practice_result(self._state, mid, e, passed)
                            fe = res.get("first_error") or {}
                            self._record_wrong_book(
                                mid, e, passed,
                                user_answer=ans or str(res.get("recognized_answer") or "[图片作答]"),
                                feedback=feedback,
                                submission_mode=submission_mode,
                                recognized_answer=str(res.get("recognized_answer") or ""),
                                image_count=len(img_pack["hashes"]),
                                image_hashes=img_pack["hashes"],
                                user_image_refs=img_pack["refs"],
                                annotation_overlay=str(e.get("annotation_overlay") or ""),
                                first_error_summary=str(fe.get("anchor_text") or fe.get("error_type") or ""),
                                sub_tags=res.get("sub_tags") or [],
                                consensus_state=str(res.get("consensus_state") or ""),
                                transcription=str(res.get("transcription") or ""),
                                is_retry=is_retry,
                            )
                        if not was_evaluated or is_retry:
                            e.update(
                                user_answer=ans, _submitted_answer=ans, _submitted_fingerprint=fp,
                                process_feedback=feedback, status="passed" if passed else "evaluated",
                                is_correct=passed, verdict=res["verdict"], evaluated_at=_now_iso(),
                            )
                            if comp_evidence:
                                e["competency_evidence"] = comp_evidence
                            self._save()
                        return copy.deepcopy(e)
            raise ValueError(f"题目状态更新失败：{exercise_id}")
        exp_ref = exercise_answer(target)
        passed = bool(exp_ref and norm_objective_answer(ans) == norm_objective_answer(exp_ref))
        feedback = ""
        ai_verdict = False
        comp_evidence: list[dict[str, Any]] = []
        comp_prompt = str(grading_competency_prompt or "").strip()
        eval_err = ""
        need_eval = bool(
            prof and (str(process or "").strip() or target.get("question_type", "open_ended") == "open_ended"
                      or not passed or comp_prompt)
        )
        if need_eval:
            try:
                sys_p = (
                    "你是严谨的高考化学阅卷老师，按新高考采分细则逐问批改学生作答："
                    "严格核查化学用语规范（状态、条件、可逆号、ΔH 正负号、有机结构简式价键与氢原子数）、计算过程与原理表述。"
                )
                if comp_prompt:
                    sys_p += comp_prompt
                else:
                    sys_p += "先在第一行给出结论（PASS 或 NEEDS_WORK），再逐问列出得分点与失分修正。"
                raw_fb = self._call_evaluator_with_question_images(
                    practice_profile(prof, question=target),
                    sys_p,
                    (
                        f"题目：{question_text(target)}\n\n"
                        f"参考答案：{target.get('answer')}\n"
                        f"参考解析：{str(target.get('solution') or '')[:3000]}\n\n"
                        f"学生作答：{ans}"
                    ),
                    target,
                    json_output=bool(comp_prompt),
                    call_fn=call_model_text,
                ).strip()
                verdict, feedback = parse_eval_verdict(raw_fb)
                if verdict is not None:
                    passed = verdict
                    ai_verdict = True
                if comp_prompt:
                    comp_evidence = extract_competency_evidence(raw_fb)
            except Exception as exc:
                feedback = ""
                eval_err = str(exc).strip()[:160]
        else:
            eval_err = ""
        if target.get("question_type", "open_ended") == "open_ended" and not ai_verdict:
            detail = f"（{eval_err}）" if eval_err else ""
            raise ValueError(f"主观题未获得有效 AI 判定{detail}，本次作答未计入结果；请检查阅卷模型后重试。")
        if need_eval and not ai_verdict and prof:
            detail = f"（{eval_err}）" if eval_err else ""
            raise ValueError(f"未获得有效 AI 判定{detail}，本次作答未计入结果；请重试。")
        if not feedback:
            ref = exercise_answer(target)
            passed = bool(ref and norm_objective_answer(ans) == norm_objective_answer(ref))
            feedback = "已与参考答案完成本地比对，请对照下方参考解析逐问核对采分点（配置 AI 模型后可启用逐问过程阅卷）。"
        with self._lock:
            for e in self._state.get("exercises", {}).get(mid, []):
                if e.get("id") == exercise_id:
                    was_evaluated = bool(e.get("evaluated_at")) and not is_retry
                    if not was_evaluated and not e.get("disputed"):
                        record_practice_result(self._state, mid, e, passed)
                        self._record_wrong_book(mid, e, passed, user_answer=ans, feedback=feedback)
                    if not was_evaluated or is_retry:
                        e["user_answer"] = ans
                        e["_submitted_answer"] = ans
                        e["_submitted_fingerprint"] = f"{ans}\u241f{str(process or '').strip()}\u241f"
                        e["submission_mode"] = "text_only"
                        e["process_feedback"] = feedback
                        e["status"] = "passed" if passed else "evaluated"
                        e["is_correct"] = passed
                        e["verdict"] = "PASS" if passed else "NEEDS_WORK"
                        e["needs_rescan"] = False
                        e["needs_user_confirm"] = False
                        e["evaluated_at"] = _now_iso()
                        if comp_evidence:
                            e["competency_evidence"] = comp_evidence
                        self._save()
                    return copy.deepcopy(e)
        raise ValueError(f"题目状态更新失败：{exercise_id}")
