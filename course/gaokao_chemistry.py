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

from .course_ai import call_model_text
from .diagram_renderer import render_diagram
from .gaokao_rubric import (
    format_axis_rubric, format_dedup_hint,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .storage import CourseSubjectStore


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
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw)
    if m:
        raw = m.group(1).strip()
    for candidate in (raw, re.sub(r'\\(?!["\\/u]|u[0-9a-fA-F]{4})', r'\\\\', raw)):
        try:
            return json.loads(candidate)
        except Exception:
            pass
        for open_ch, close_ch in (("{", "}"), ("[", "]")):
            i = candidate.find(open_ch)
            j = candidate.rfind(close_ch)
            if i != -1 and j > i:
                try:
                    return json.loads(candidate[i : j + 1])
                except Exception:
                    pass
    return None


_H06_BALANCE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 540 240" style="width:100%;max-width:540px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">
  <defs>
    <marker id="axArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#1f302b"/>
    </marker>
  </defs>
  <text x="270" y="20" text-anchor="middle" font-size="13" font-weight="700" fill="#1f302b">CO₂ 平衡转化率与 CH₃OH 选择性随温度变化曲线（p₀ = 5.0 MPa）</text>
  <!-- 坐标轴 -->
  <line x1="62" y1="196" x2="480" y2="196" stroke="#1f302b" stroke-width="1.5" marker-end="url(#axArrow)"/>
  <line x1="62" y1="196" x2="62" y2="34" stroke="#1f302b" stroke-width="1.5" marker-end="url(#axArrow)"/>
  <text x="488" y="200" font-size="12" fill="#1f302b">T / K</text>
  <text x="56" y="42" text-anchor="end" font-size="11" fill="#1f302b">百分率/%</text>
  <!-- 网格与刻度 -->
  <g stroke="#e3eadc" stroke-dasharray="3 3" stroke-width="1">
    <line x1="62" y1="156" x2="465" y2="156"/><line x1="62" y1="116" x2="465" y2="116"/><line x1="62" y1="76" x2="465" y2="76"/>
  </g>
  <g font-size="11" fill="#526459" text-anchor="end">
    <text x="56" y="199">0</text><text x="56" y="160">25</text><text x="56" y="120">50</text><text x="56" y="80">75</text>
  </g>
  <g font-size="11" fill="#526459" text-anchor="middle">
    <text x="120" y="213">500</text><text x="220" y="213">550</text><text x="320" y="213">600</text><text x="420" y="213">650</text>
  </g>
  <!-- 曲线 a：CH3OH 选择性（随温度升高单调下降） -->
  <path d="M 90 58 Q 180 78, 220 100 T 435 174" fill="none" stroke="#243d33" stroke-width="2.4"/>
  <text x="108" y="54" font-size="11.5" font-weight="700" fill="#243d33">曲线 a：CH₃OH 选择性</text>
  <!-- 曲线 b：CO2 平衡转化率（先降后升） -->
  <path d="M 90 92 Q 200 118, 260 122 T 435 90" fill="none" stroke="#882d21" stroke-width="2.4" stroke-dasharray="6 3"/>
  <text x="330" y="84" font-size="11.5" font-weight="700" fill="#882d21">曲线 b：CO₂ 平衡转化率</text>
  <!-- 标注关键平衡点 T=550K (50%, 60%) -->
  <line x1="220" y1="196" x2="220" y2="100" stroke="#829384" stroke-dasharray="3 3"/>
  <circle cx="220" cy="100" r="4" fill="#243d33"/><text x="228" y="96" font-size="11" fill="#243d33">P(550K, 60%)</text>
  <circle cx="220" cy="116" r="4" fill="#882d21"/><text x="228" y="132" font-size="11" fill="#882d21">Q(550K, 50%)</text>
</svg>"""

_H11_ORGANIC_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 215" style="width:100%;max-width:680px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">
  <defs>
    <marker id="orgArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#243d33"/>
    </marker>
  </defs>
  <text x="340" y="20" text-anchor="middle" font-size="13" font-weight="700" fill="#1f302b">化合物 G 合成路线图（键线式与关键步骤）</text>
  <!-- 第一行：A -> B -> C -> D -->
  <!-- A 甲苯 -->
  <g transform="translate(26,48)" stroke="#1f302b" stroke-width="1.6" fill="none">
    <polygon points="18,0 34,9 34,27 18,36 2,27 2,9"/>
    <circle cx="18" cy="18" r="9.5"/>
    <line x1="34" y1="9" x2="48" y2="2"/>
    <text x="50" y="6" font-size="11" stroke="none" fill="#1f302b">CH₃</text>
    <text x="18" y="52" text-anchor="middle" font-size="11" font-weight="700" stroke="none" fill="#243d33">A (甲苯)</text>
  </g>
  <line x1="100" y1="66" x2="178" y2="66" stroke="#243d33" stroke-width="1.5" marker-end="url(#orgArr)"/>
  <text x="139" y="59" text-anchor="middle" font-size="10.5" fill="#526459">Cl₂ / 光照</text>

  <!-- B 框 -->
  <rect x="184" y="48" width="76" height="36" rx="6" fill="#eff2e9" stroke="#365344" stroke-width="1.4"/>
  <text x="222" y="64" text-anchor="middle" font-size="12" font-weight="700" fill="#1f302b">B</text>
  <text x="222" y="78" text-anchor="middle" font-size="10.5" fill="#526459">C₇H₇Cl</text>

  <line x1="264" y1="66" x2="352" y2="66" stroke="#243d33" stroke-width="1.5" marker-end="url(#orgArr)"/>
  <text x="308" y="59" text-anchor="middle" font-size="10" fill="#526459">NaOH/H₂O, Δ</text>

  <!-- C 框 -->
  <rect x="358" y="48" width="66" height="36" rx="6" fill="#eff2e9" stroke="#365344" stroke-width="1.4"/>
  <text x="391" y="70" text-anchor="middle" font-size="12" font-weight="700" fill="#1f302b">C</text>

  <line x1="428" y1="66" x2="516" y2="66" stroke="#243d33" stroke-width="1.5" marker-end="url(#orgArr)"/>
  <text x="472" y="59" text-anchor="middle" font-size="10" fill="#526459">O₂ / Cu, Δ</text>

  <!-- D 苯甲醛 -->
  <g transform="translate(524,48)" stroke="#1f302b" stroke-width="1.6" fill="none">
    <polygon points="18,0 34,9 34,27 18,36 2,27 2,9"/>
    <circle cx="18" cy="18" r="9.5"/>
    <line x1="34" y1="9" x2="48" y2="2"/>
    <text x="50" y="6" font-size="11" stroke="none" fill="#1f302b">CHO</text>
    <text x="22" y="52" text-anchor="middle" font-size="11" font-weight="700" stroke="none" fill="#243d33">D (苯甲醛)</text>
  </g>

  <!-- 折返箭头 D -> E -->
  <path d="M 556 105 L 556 122 L 105 122 L 105 138" fill="none" stroke="#243d33" stroke-width="1.4" marker-end="url(#orgArr)"/>
  <text x="330" y="117" text-anchor="middle" font-size="10.5" fill="#526459">CH₃CHO，稀 NaOH / Δ（羟醛缩合）</text>

  <!-- 第二行：E -> F -> G -->
  <!-- E 肉桂醛 -->
  <rect x="48" y="144" width="114" height="40" rx="6" fill="#eff2e9" stroke="#365344" stroke-width="1.4"/>
  <text x="105" y="161" text-anchor="middle" font-size="12" font-weight="700" fill="#1f302b">E (肉桂醛)</text>
  <text x="105" y="176" text-anchor="middle" font-size="10.5" fill="#526459">C₉H₈O</text>

  <line x1="166" y1="164" x2="294" y2="164" stroke="#243d33" stroke-width="1.5" marker-end="url(#orgArr)"/>
  <text x="230" y="156" text-anchor="middle" font-size="10" fill="#526459">1. 新制 Cu(OH)₂/Δ</text>
  <text x="230" y="177" text-anchor="middle" font-size="10" fill="#526459">2. H⁺ 酸化</text>

  <!-- F 肉桂酸 -->
  <rect x="300" y="144" width="114" height="40" rx="6" fill="#eff2e9" stroke="#365344" stroke-width="1.4"/>
  <text x="357" y="161" text-anchor="middle" font-size="12" font-weight="700" fill="#1f302b">F (肉桂酸)</text>
  <text x="357" y="176" text-anchor="middle" font-size="10.5" fill="#526459">C₉H₈O₂</text>

  <line x1="418" y1="164" x2="532" y2="164" stroke="#243d33" stroke-width="1.5" marker-end="url(#orgArr)"/>
  <text x="475" y="156" text-anchor="middle" font-size="10" fill="#526459">C₂H₅OH / 浓 H₂SO₄, Δ</text>

  <!-- G 目标产物 -->
  <rect x="538" y="144" width="104" height="40" rx="6" fill="#dcebdd" stroke="#243d33" stroke-width="1.6"/>
  <text x="590" y="161" text-anchor="middle" font-size="12" font-weight="700" fill="#243d33">G (目标产物)</text>
  <text x="590" y="176" text-anchor="middle" font-size="10.5" fill="#526459">肉桂酸乙酯</text>
</svg>"""


def _sanitize_svg(svg: str) -> str:
    """仅保留安全的基础 SVG 图形，剔除 script / foreignObject / 事件属性。"""
    s = str(svg or "").strip()
    if not s or "<svg" not in s.lower():
        return ""
    s = re.sub(r"<script[\s\S]*?</script>", "", s, flags=re.I)
    s = re.sub(r"<foreignObject[\s\S]*?</foreignObject>", "", s, flags=re.I)
    s = re.sub(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", s, flags=re.I)
    s = re.sub(r"javascript:", "", s, flags=re.I)
    return s


def _verified_local_exercise(module_id: str, difficulty: str) -> dict[str, Any]:
    """当未配置模型或模型不可用时，提供高质量高考化学兜底大题。"""
    if module_id == "H06":
        return {
            "stem": (
                "【反应原理与化学平衡大题 · 二氧化碳加氢制甲醇】\n"
                "为实现「碳达峰、碳中和」，工业上利用 $CO_2$ 和 $H_2$ 催化合成甲醇，主要涉及以下两个竞争反应：\n"
                "主反应Ⅰ：$CO_2(g) + 3H_2(g) \\rightleftharpoons CH_3OH(g) + H_2O(g) \\quad \\Delta H_1 = -49.0\\ \\mathrm{kJ\\cdot mol^{-1}}$\n"
                "副反应Ⅱ：$CO_2(g) + H_2(g) \\rightleftharpoons CO(g) + H_2O(g) \\quad \\Delta H_2 = +41.2\\ \\mathrm{kJ\\cdot mol^{-1}}$\n\n"
                "在恒压 $p_0 = 5.0\\ \\mathrm{MPa}$ 条件下，向密闭容器中按 $n(CO_2):n(H_2)=1:3$ 充入 $1\\ \\mathrm{mol}\\ CO_2$ 和 $3\\ \\mathrm{mol}\\ H_2$，测得 $CO_2$ 平衡转化率与 $CH_3OH$ 选择性随温度变化如上图所示。\n"
                "在 $T = 550\\ \\mathrm{K}$ 达到平衡时（图中 $P、Q$ 点），$CO_2$ 的平衡转化率为 $50\\%$，$CH_3OH$ 的选择性为 $60\\%$（选择性 $= \\frac{n(CH_3OH)}{n_{\\text{转化}}(CO_2)} \\times 100\\%$）。\n\n"
                "请回答：\n"
                "(1) 写出 $CO(g)$ 与 $H_2(g)$ 合成 $CH_3OH(g)$ 的热化学方程式并计算其 $\\Delta H_3$。\n"
                "(2) 结合图像解释：为何温度高于 $600\\ \\mathrm{K}$ 后，曲线 b（$CO_2$ 平衡转化率）反而随温度升高而增大？\n"
                "(3) 列出 $550\\ \\mathrm{K}$ 平衡时各气体物质的量，并计算副反应Ⅱ的分压平衡常数 $K_{p2}$（保留 2 位有效数字）。"
            ),
            "diagram_svg": _H06_BALANCE_SVG,
            "solution": (
                "(1) 由盖斯定律，主反应Ⅰ $-$ 副反应Ⅱ 得：\n"
                "$CO(g) + 2H_2(g) \\rightleftharpoons CH_3OH(g) \\quad \\Delta H_3 = \\Delta H_1 - \\Delta H_2 = -49.0 - (+41.2) = -90.2\\ \\mathrm{kJ\\cdot mol^{-1}}$。\n"
                "(2) 主反应Ⅰ为放热反应（$\\Delta H_1 < 0$），升高温度平衡逆向移动，$K_1$ 减小。低温有利于提高主反应平衡转化率并抑制吸热的副反应Ⅱ，高压有利于气体分子数减少的主反应Ⅰ正向移动；高选择性催化剂可降低主反应活化能，在较低温度下保持足够速率。\n"
                "(3) 平衡时转化 $CO_2$：$1\\times 50\\% = 0.5\\ \\mathrm{mol}$；\n"
                "- 生成 $CH_3OH$：$0.5\\times 60\\% = 0.3\\ \\mathrm{mol}$（主反应Ⅰ消耗 $H_2\\ 0.9\\ \\mathrm{mol}$，生成 $H_2O\\ 0.3\\ \\mathrm{mol}$）；\n"
                "- 生成 $CO$：$0.5 - 0.3 = 0.2\\ \\mathrm{mol}$（副反应Ⅱ消耗 $H_2\\ 0.2\\ \\mathrm{mol}$，生成 $H_2O\\ 0.2\\ \\mathrm{mol}$）；\n"
                "- 平衡各组分物质的量：$n(CO_2)=0.5\\ \\mathrm{mol}$，$n(H_2)=3-0.9-0.2=1.9\\ \\mathrm{mol}$，$n(CH_3OH)=0.3\\ \\mathrm{mol}$，$n(CO)=0.2\\ \\mathrm{mol}$，$n(H_2O)=0.5\\ \\mathrm{mol}$；\n"
                "- 副反应Ⅱ前后气体分子数不变，总压 $p_0$ 与总物质的量 $n_{\\text{总}}$ 均约去：\n"
                "$K_{p2} = \\frac{p(CO)\\cdot p(H_2O)}{p(CO_2)\\cdot p(H_2)} = \\frac{0.2 \\times 0.5}{0.5 \\times 1.9} = \\frac{2}{19} \\approx 0.11$。"
            ),
            "answer": "ΔH3=-90.2 kJ/mol; K1减小; Kp2≈0.11",
            "difficulty": difficulty,
            "verified": True,
        }
    if module_id == "H11":
        return {
            "stem": (
                "【有机推断与逆合成大题 · 医药中间体路线】\n"
                "化合物 G 是一种抗炎药物的关键中间体，其合成路线如上图所示：\n"
                "已知信息（羟醛缩合）：$R\\text{-}CHO + CH_3CHO \\xrightarrow{\\text{稀 NaOH},\\ \\Delta} R\\text{-}CH=CH\\text{-}CHO + H_2O$\n\n"
                "请回答：\n"
                "(1) 写出 B → C 的化学方程式及反应类型。\n"
                "(2) 写出 E（肉桂醛）的结构简式，并计算其不饱和度 $\\Omega$。\n"
                "(3) 写出 F 的所有同时满足下列条件的同分异构体数目：① 含有苯环；② 能发生银镜反应；③ 苯环上只有两个取代基且能与 $FeCl_3$ 溶液显色（任写一种结构简式）。\n"
                "(4) 以苯甲醛和丙醛为原料（无机试剂任选），设计合成 $C_6H_5\\text{-}CH=C(CH_3)\\text{-}COOH$ 的路线。"
            ),
            "diagram_svg": _H11_ORGANIC_SVG,
            "solution": (
                "(1) $C_6H_5CH_2Cl + NaOH \\xrightarrow{H_2O,\\ \\Delta} C_6H_5CH_2OH + NaCl$，反应类型为取代反应（水解反应）。\n"
                "(2) E 为 $C_6H_5\\text{-}CH=CH\\text{-}CHO$；分子式 $C_9H_8O$，不饱和度 $\\Omega = (2\\times 9 + 2 - 8)/2 = 6$（苯环 4 + 碳碳双键 1 + 醛基 1）。\n"
                "(3) F 为 $C_9H_8O_2$（$\\Omega=6$）。含苯环（4）+ 酚羟基（-OH）+ 另一取代基需含 -CHO 且多 1 个不饱和度，即 $-CH=CHCHO$（顺反算 2 种）或 $-C(=CH_2)CHO$（1 种），或含甲酸酯基 $-OOCH$ 等（若仅限定醛基与碳碳双键组合，邻间对 3 位 × 结构组合，注意核对氧原子数为 2：酚羟基占 1 个 O，醛基占 1 个 O，故另一取代基只能为 $-CH=CHCHO$ 或 $-C(=CH_2)CHO$，不含顺反时共 $2\\times 3=6$ 种；如对位 $HO\\text{-}C_6H_4\\text{-}CH=CHCHO$）。\n"
                "(4) $C_6H_5CHO + CH_3CH_2CHO \\xrightarrow{\\text{稀 NaOH},\\ \\Delta} C_6H_5\\text{-}CH=C(CH_3)\\text{-}CHO \\xrightarrow{\\text{1. 银氨溶液}/\\Delta\\ \\text{2. }H^+} C_6H_5\\text{-}CH=C(CH_3)\\text{-}COOH$。"
            ),
            "answer": "取代反应; C6H5-CH=CH-CHO (Ω=6); 6种(不计顺反)",
            "difficulty": difficulty,
            "verified": True,
        }
    return {
        "stem": (
            f"【高考化学情境综合 · {module_id}】\n"
            "在常温下，用 $0.1000\\ \\mathrm{mol\\cdot L^{-1}}$ 的 $NaOH$ 溶液滴定 $20.00\\ \\mathrm{mL}$ 浓度为 $0.1000\\ \\mathrm{mol\\cdot L^{-1}}$ 的一元弱酸 $HA$（$K_a = 1.0\\times 10^{-5}$）。\n"
            "(1) 当加入 $NaOH$ 溶液 $10.00\\ \\mathrm{mL}$ 时，溶液中 $c(HA)$ 与 $c(A^-)$ 近似相等，估算此时溶液的 $pH$。\n"
            "(2) 滴定至终点时应选用酚酞还是甲基橙作指示剂？简述理由。\n"
            "(3) 写出恰好完全中和时溶液中离子浓度的电荷守恒表达式。"
        ),
        "solution": (
            "(1) $c(HA)\\approx c(A^-)$ 时，$c(H^+) \\approx K_a = 1.0\\times 10^{-5}\\ \\mathrm{mol\\cdot L^{-1}}$，故 $pH \\approx 5.0$。\n"
            "(2) 选用酚酞。恰好完全中和生成强碱弱酸盐 $NaA$，水解使溶液呈碱性，酚酞变色范围（8.2~10.0）与滴定突跃匹配。\n"
            "(3) $c(Na^+) + c(H^+) = c(A^-) + c(OH^-)$。"
        ),
        "answer": "pH≈5.0; 酚酞; c(Na+)+c(H+)=c(A-)+c(OH-)",
        "difficulty": difficulty,
        "verified": True,
    }


class GaokaoChemistryStore(CourseSubjectStore):
    """高考化学原生状态管理与 AI 索引/大题生成/评估服务。"""

    course_id = "chemistry"
    legacy_filename = "gaokao_chemistry_state.json"

    def _default_state(self) -> dict[str, Any]:
        return {
            "active_module_id": "H06",
            "difficulty_target": 25,
            "novelty_target": 20,
            "module_targets": {},
            "basic_mode": False,
            "basic_coverage": {},
            "index_items": {},      # module_id -> list[item]
            "memorized_ids": [],    # 已背熟的必背条目 id
            "exercises": {},        # module_id -> list[exercise]
            "disputes": [],
        }

    def _normalize_state(self, raw: dict[str, Any]) -> dict[str, Any]:
        base = self._default_state()
        if isinstance(raw, dict):
            base.update(copy.deepcopy(raw))
        self._ensure_builtin_memory_cards(base)
        return base

    def _ensure_builtin_memory_cards(self, state: dict[str, Any]) -> None:
        idx_map = state.setdefault("index_items", {})
        for mod in GAOKAO_CHEMISTRY_MODULES:
            mid = mod["id"]
            items = idx_map.setdefault(mid, [])
            existing_titles = {it.get("title") for it in items if isinstance(it, dict)}
            for i, tip in enumerate(mod.get("must_memorize") or [], 1):
                title = f"必背规律 {i}"
                if title not in existing_titles:
                    items.append({
                        "id": f"mem_{mid}_{i}",
                        "kind": "memory",
                        "title": title,
                        "summary": tip,
                        "pitfall": "高考高频易错点，建议结合真题大题条件反复核对。",
                        "builtin": True,
                    })

    def get_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "H06").strip().upper()
        for m in GAOKAO_CHEMISTRY_MODULES:
            if m["id"] == mid:
                return dict(m)
        return dict(GAOKAO_CHEMISTRY_MODULES[0])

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
            mid = self.get_module(module_id or self._state.get("active_module") or "H01")["id"]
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
            active_id = self._state.get("active_module_id") or "H06"
            mem_set = set(self._state.get("memorized_ids") or [])
            modules = []
            for m in GAOKAO_CHEMISTRY_MODULES:
                mid = m["id"]
                items = list((self._state.get("index_items") or {}).get(mid) or [])
                exs = list((self._state.get("exercises") or {}).get(mid) or [])
                mem_total = sum(1 for it in items if it.get("kind") == "memory")
                mem_done = sum(1 for it in items if it.get("kind") == "memory" and it.get("id") in mem_set)
                modules.append({
                    **m,
                    "index_count": len(items),
                    "exercise_count": len(exs),
                    "done_count": sum(1 for e in exs if e.get("status") in ("passed", "evaluated")),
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
                "disputes": copy.deepcopy((self._state.get("disputes") or [])[-20:]),
            }

    def generate_index(self, ai_store: Any, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mod = self.get_module(module_id)
        mid = mod["id"]
        prompt = (
            f"请为高考化学模块 {mid}《{mod['name']}》（范围：{mod['scope']}）生成结构化知识与高频解题模型索引。\n"
            f"【2026新高考教研重点】{mod.get('teaching_focus', '')}\n"
            "仅输出 JSON 数组，每项包含字段：kind（'knowledge' 或 'technique'）、title、summary、pitfall。"
            "生成 4 条核心知识点 + 4 条高频大题解题模型/易错规避技巧。"
            "化学式与公式请使用标准 LaTeX（如 $CO_2$、$\\Delta H$、$K_p$）。"
        )
        items: list[dict[str, Any]] = []
        used_model = "local-fallback"
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                raw_text = call_model_text(
                    prof,
                    "你是中国新高考化学特级教研员，严谨准确，仅输出合法 JSON 数组。",
                    [{"role": "user", "content": prompt}],
                    json_output=True,
                )
                used_model = str(prof.get("model") or prof.get("label") or "ai")
                parsed = _extract_json(raw_text)
                if isinstance(parsed, list):
                    for idx, it in enumerate(parsed[:12]):
                        if isinstance(it, dict) and it.get("title"):
                            items.append({
                                "id": f"idx_{mid}_{idx + 1}",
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
                items = [
                    {
                        "id": f"idx_{mid}_k1",
                        "kind": "knowledge",
                        "title": f"{mod['name']}核心原理脉络",
                        "summary": mod["scope"],
                        "pitfall": mod.get("teaching_focus") or "审题时注意状态符号、介质条件与有效数字要求。",
                    },
                    {
                        "id": f"idx_{mid}_t1",
                        "kind": "technique",
                        "title": "情境拆解与规范踩分法",
                        "summary": "先标出核心反应与守恒关系，再按「条件→原理→定量/结论」分点作答。",
                        "pitfall": "避免只写结论不写原理依据，或漏写单位、正负号与反应条件。",
                    },
                ]
            self._state.setdefault("index_items", {})[mid] = memory_cards + items
            self._save()
            return {"module_id": mid, "items": memory_cards + items, "model": used_model}

    def generate_exercise(self, ai_store: Any, module_id: str, difficulty: str = "standard", focus: str = "", *, profile: dict | None = None, keep_current: bool = False) -> dict[str, Any]:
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
                cov = dict(self._state.get("basic_coverage") or {})
            basic_target_id, target_text, cov_done, cov_total = pick_next_basic_item(mod_items, cov)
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
            "仅输出 JSON 对象，包含字段：stem（完整题干与小问）、diagram_spec（强烈推荐！用结构化 JSON 描述配图，支持 type='xy_plot'（含 title/x_label/y_label/series:[{name,points:[[x,y],...]}]/markers:[{x,y,label}]，用于平衡曲线/滴定曲线/反应历程能量图）或 type='flow_scheme'（含 title/steps:[{label,sub,next_top,next_bottom,highlight}]，用于有机合成路线/化工流程））、diagram_svg（可选兜底，若需特殊键线式可附干净 inline SVG）、solution（分小问详细采分点解析与计算步骤）、answer（精简核对答案）。"
        )
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if not prof:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        with self._lock:
            recent_stems = [str(e.get("stem") or "") for e in ((self._state.get("exercises") or {}).get(mid) or [])[:6]]
            for q_ex in ((self._state.get("exercise_queue") or {}).get(mid) or []):
                if isinstance(q_ex, dict) and q_ex.get("stem"):
                    recent_stems.append(str(q_ex.get("stem")))
        dedup_hint = format_dedup_hint(recent_stems)
        raw_text = call_model_text(
            prof,
            "你是中国新高考化学命题专家，所出大题情境真实、数据严密自洽、采分点清晰。仅输出合法 JSON 对象。",
            [{"role": "user", "content": prompt + dedup_hint}],
            json_output=True,
        )
        used_model = str(prof.get("model") or prof.get("label") or "ai")
        parsed = _extract_json(raw_text)
        if not (isinstance(parsed, dict) and parsed.get("stem") and parsed.get("solution")):
            raise RuntimeError("模型返回内容无法解析为合法的化学题目 JSON，请重试。")
        ans_text = str(parsed.get("answer") or "").strip()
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
            "source": "ai",
            "disputed": False,
            "teacher_confirmed": False,
        }
        item = {
            "id": f"chem_ex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "created_at": _now_iso(),
            "model": used_model,
            "status": "open",
            "basic_target_id": basic_target_id,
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
            self._state.setdefault("disputes", []).append({"exercise_id": ex.get("id"), "module_id": mid, "at": _now_iso()})
            self._save()
            return copy.deepcopy(ex)

    def submit_attempt(self, ai_store: Any, module_id: str, exercise_id: str, user_answer: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = list((self._state.get("exercises") or {}).get(mid) or [])
            target = next((e for e in exs if e.get("id") == exercise_id), None)
            if not target:
                raise ValueError(f"未找到化学题目：{exercise_id}")
        ans = (user_answer or "").strip()
        if not ans:
            raise ValueError("作答内容不能为空")
        feedback = ""
        passed = False
        prof = profile or (ai_store.resolve_role_profile("evaluator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                feedback = call_model_text(
                    prof,
                    (
                        "你是严谨的高考化学阅卷老师，按新高考采分细则逐问批改学生作答："
                        "严格核查化学用语规范（状态、条件、可逆号、ΔH 正负号、有机结构简式价键与氢原子数）、计算过程与原理表述。"
                        "先给结论（PASS 或 NEEDS_WORK），再逐问列出得分点与失分修正。"
                    ),
                    [{
                        "role": "user",
                        "content": (
                            f"题目：{target.get('stem')}\n\n"
                            f"参考答案：{target.get('answer')}\n"
                            f"参考解析：{target.get('solution')}\n\n"
                            f"学生作答：{ans}"
                        ),
                    }],
                ).strip()
                passed = "PASS" in feedback.upper() and "NEEDS_WORK" not in feedback.upper()
            except Exception:
                feedback = ""
        if not feedback:
            ref = str(target.get("answer") or "").strip()
            al, rl = ans.lower(), ref.lower()
            passed = bool(rl and (al == rl or rl in al or (len(al) >= max(4, len(rl) // 2) and al in rl)))
            feedback = "已与参考答案完成本地比对，请对照下方参考解析逐问核对采分点（配置 AI 模型后可启用逐问过程阅卷）。"
        with self._lock:
            if not self._state.get("basic_mode", False):
                d, n = update_module_targets(self._state, mid, is_correct=bool(passed))
                self._state["difficulty_target"] = d
                self._state["novelty_target"] = n
            for e in self._state.get("exercises", {}).get(mid, []):
                if e.get("id") == exercise_id:
                    e["user_answer"] = ans
                    e["process_feedback"] = feedback
                    e["status"] = "passed" if passed else "evaluated"
                    e["evaluated_at"] = _now_iso()
                    tid = str(e.get("basic_target_id") or "").strip()
                    if tid:
                        cov = self._state.setdefault("basic_coverage", {})
                        cov[tid] = int(cov.get(tid, 0) or 0) + 1
                    self._save()
                    return copy.deepcopy(e)
        raise ValueError(f"题目状态更新失败：{exercise_id}")
