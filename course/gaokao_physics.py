# -*- coding: utf-8 -*-
"""高考物理原生课程模块：课标 P01–P16 目录、教研参考基线、必背二级结论/口诀卡片、双轴练题与过程评估。"""

from __future__ import annotations

import copy
import json
import os
import random
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from .course_ai import call_model_text
from .diagram_renderer import render_diagram
from .gaokao_rubric import (
    extract_json_object, format_axis_rubric, format_dedup_hint,
    module_targets, pick_next_basic_item, update_module_targets,
)


# 依据《普通高中物理课程标准（2017年版2020年修订）》必修1-3 + 选择性必修1-3 + 高考教研高频实验与模型体系
GAOKAO_PHYSICS_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "P01",
        "name": "直线运动与运动图像",
        "scope": "匀变速直线运动规律、自由落体与竖直上抛、x-t/v-t/a-t 图像、追及相遇与纸带逐差法",
        "prerequisites": [],
        "must_memorize": [
            "匀变速推论：Δx = aT²；中间时刻速度 v_{t/2} = (v0+vt)/2；中间位置速度 v_{x/2} = √((v0²+vt²)/2)（恒有 v_{x/2} > v_{t/2}）",
            "初速为零匀加速比例：等时间位移比 1:3:5:7…；等位移时间比 1:(√2-1):(√3-√2)…",
            "刹车陷阱：必须先算停止时间 t_停 = v0/a，切忌直接代入 t > t_停 算出反向位移",
            "追及相遇临界：同向追及速度相等（v1 = v2）时相距最远或最近",
        ],
    },
    {
        "id": "P02",
        "name": "相互作用与动态平衡",
        "scope": "重力/弹力/摩擦力、胡克定律、受力分析、正交分解、矢量三角形与整体隔离法",
        "prerequisites": ["P01"],
        "must_memorize": [
            "活结（滑轮/光滑挂钩）两侧绳张力相等；死结两侧绳张力可不等；轻杆弹力不一定沿杆，铰链杆必沿杆",
            "斜面自锁临界：μ = tanθ 时匀速下滑；μ < tanθ 加速下滑；μ > tanθ 静止",
            "三力动态平衡口诀：一力大小方向恒定、一力方向恒定→矢量三角形法；两力夹角恒定→辅助圆（正弦定理）法",
            "拉密定理：三力共点平衡时 F1/sinα = F2/sinβ = F3/sinγ",
        ],
    },
    {
        "id": "P03",
        "name": "牛顿运动定律与典型模型",
        "scope": "牛顿三定律、超重失重、连接体、传送带、板块模型与瞬时性突变",
        "prerequisites": ["P01", "P02"],
        "must_memorize": [
            "瞬时突变规则：轻绳/刚性杆/接触面弹力可突变；弹簧/橡皮绳弹力因形变不能瞬间变化而保持不变",
            "连接体等比例内力结论：同加速度共推/共拉时，内力 F_内 = (m_被 / m_总) · F_外（与粗糙度 μ 相同与否无关）",
            "传送带核心临界：共速瞬间（v_物 = v_带）摩擦力发生突变（滑动→静摩擦或反向）",
            "板块模型三阶范式：先判是否共加速（a_临界 = f_max / m）→ 相对滑动后算共速时间 → 算相对位移与滑落临界",
        ],
    },
    {
        "id": "P04",
        "name": "曲线运动与抛体运动",
        "scope": "运动合成与分解、小船渡河、关联速度、平抛与斜抛运动及斜面抛体",
        "prerequisites": ["P01", "P03"],
        "must_memorize": [
            "关联速度分解口诀：把物体的实际合速度分解为沿绳/杆方向（两端相等）和垂直绳/杆方向",
            "平抛速度偏转角与位移偏转角关系：tanα = 2·tanθ；速度反向延长线必过水平位移中点",
            "斜面平抛：落在斜面上位移偏转角恒为 θ，运动时间 t = 2v0·tanθ / g，落点速度方向与初速度无关",
            "斜抛对称结论：飞行时间 t = 2v0·sinθ / g，水平射程 R = v0²·sin2θ / g（θ=45°射程最大）",
        ],
    },
    {
        "id": "P05",
        "name": "圆周运动与万有引力",
        "scope": "向心力与临界圆周（绳/杆/拱桥）、开普勒三定律、天体估算、变轨与双星模型",
        "prerequisites": ["P03", "P04"],
        "must_memorize": [
            "竖直圆周最高点临界：轻绳/内轨 v_min = √(gR)；轻杆/管道 v_min = 0（v = √(gR) 时杆作用力为零）",
            "高轨低速大周期口诀：r 越大，v、ω、a 越小，T 越大（v=√(GM/r)，T=2π√(r³/GM)）",
            "黄金代换：GM = gR²；第一宇宙速度 v1 = √(gR) ≈ 7.9 km/s（最大环绕速度、最小发射速度）",
            "卫星变轨：低轨→高轨需在切点点火加速（机械能增大），高轨→低轨需减速；双星 ω、T、向心力均相同，m1r1 = m2r2",
        ],
    },
    {
        "id": "P06",
        "name": "功、功率与机械能守恒",
        "scope": "恒力/变力做功、机车启动两类模型、动能定理、机械能守恒与功能关系",
        "prerequisites": ["P03", "P05"],
        "must_memorize": [
            "机车启动：恒定功率启动（a 减小到 0，v_m = P/f）；恒定加速度启动（先匀加速至 P_额，再变加速至 v_m）",
            "功能关系速查：合外力功=ΔEk；重力功=-ΔEp；除重弹外其他力功=ΔE_机；一对滑动摩擦力总功=-f·x_相对=-Q_热",
            "弹簧势能 Ep = ½kx²；应用动能定理优先选全过程，无需关心中间复杂受力细节",
        ],
    },
    {
        "id": "P07",
        "name": "动量与动量守恒",
        "scope": "冲量与动量定理、动量守恒条件、弹性/非弹性碰撞、反冲与人船模型",
        "prerequisites": ["P03", "P06"],
        "must_memorize": [
            "一维完全弹性碰撞速算：v1' = ((m1-m2)v1 + 2m2v2)/(m1+m2)；等质量碰撞速度交换；动碰静时大碰小同向、小碰大反弹",
            "完全非弹性碰撞：碰后共速 v_共 = (m1v1+m2v2)/(m1+m2)，动能损失最大 ΔEk = ½·(m1m2/(m1+m2))·(v1-v2)²",
            "碰撞三原则：动量守恒、动能不增加（Ek_后 ≤ Ek_前）、运动情景合理（后不超前）",
            "人船模型（初动量为零）：m1x1 = m2x2，且 x1 + x2 = L，故 x1 = m2L/(m1+m2)",
        ],
    },
    {
        "id": "P08",
        "name": "机械振动与机械波",
        "scope": "简谐运动对称性、单摆周期、波动图像与振动图像互译、波的干涉与衍射",
        "prerequisites": ["P01", "P06"],
        "must_memorize": [
            "单摆周期公式 T = 2π√(L/g)（与摆球质量、振幅无关，仅小角度成立）；弹簧振子 T = 2π√(m/k)",
            "波速公式 v = λ/T = λf（波速仅由介质决定，频率仅由波源决定）",
            "上下坡法判质点振动方向：顺着波传播方向看，上坡向下振、下坡向上振",
            "干涉加强/减弱条件（同相波源）：波程差 Δr = kλ 加强，Δr = (2k+1)λ/2 减弱",
        ],
    },
    {
        "id": "P09",
        "name": "静电场与电容器",
        "scope": "库仑定律、电场强度与电势/电势能、等势面、电容器动态分析、带电粒子加速与偏转",
        "prerequisites": ["P04", "P06"],
        "must_memorize": [
            "电势沿电场线方向降低最快；正电荷在电势高处电势能大，负电荷相反（Ep = qφ）",
            "平行板电容器动态分析：接电源 U 不变（E = U/d）；断开电源 Q 不变（E = 4πkQ/(εS)，与板间距 d 无关！）",
            "类平抛偏转结论：偏转位移 y = qUL²/(2mdv0²)，偏转角 tanθ = qUL/(mdv0²)；经同一加速电场 U1 再进偏转电场 U2，轨迹与比荷 q/m 无关",
        ],
    },
    {
        "id": "P10",
        "name": "恒定电流与闭合电路",
        "scope": "欧姆定律、电阻定律、串并联、闭合电路欧姆定律、动态电路与电源功率",
        "prerequisites": ["P09"],
        "must_memorize": [
            "串反并同口诀：某电阻 R 增大时，与其串联的支路电流/电压/功率减小，与其并联的增大（电源有内阻时适用）",
            "电源最大输出功率条件：外电阻 R = r 时输出功率最大 P_m = E²/(4r)，此时效率 η = 50%",
            "非纯电阻电路（电动机等）：电功 W = UIt > 热功 Q = I²Rt，欧姆定律 I = U/R 不适用",
        ],
    },
    {
        "id": "P11",
        "name": "磁场与带电粒子运动",
        "scope": "磁感应强度、安培力、洛伦兹力、纯磁场圆周运动、放缩圆/旋转圆、复合场与叠加场",
        "prerequisites": ["P05", "P09"],
        "must_memorize": [
            "洛伦兹力永不做功；圆周半径 R = mv/(qB)，周期 T = 2πm/(qB)（与速度无关），运动时间 t = (θ/2π)T",
            "弦切角与圆心角：粒子进出直线边界时，偏向角 = 圆心角 = 2 × 弦切角；入射角等于出射角",
            "磁聚焦与磁发散：当 R = r_圆形磁场 时，平行入射汇聚一点、一点发散变为平行出射",
            "速度选择器 v = E/B；回旋加速器最大动能 Ekm = q²B²R²/(2m)（与加速电压无关）",
        ],
    },
    {
        "id": "P12",
        "name": "电磁感应与交变电流",
        "scope": "法拉第电磁感应定律、楞次定律、单杆/双杆导轨模型、自感、交流电有效值与理想变压器",
        "prerequisites": ["P07", "P10", "P11"],
        "must_memorize": [
            "感应电荷量速算：q = n·ΔΦ / R_总（只与初末磁通量变化有关，与过程快慢无关）",
            "单杆收尾速度：F = B²L²v/R ⇒ v_m = FR/(B²L²)；冲量法求位移：BLq = mΔv ⇒ B²L²x/R = mΔv",
            "双杆无外力光滑导轨：系统动量守恒，最终共速 v_共，焦耳热 Q = ΔEk_系统",
            "正弦交流电有效值 E = Em/√2 = NBSω/√2；理想变压器 U1/U2 = n1/n2，I1/I2 = n2/n1，等效电阻 R_等 = (n1/n2)²R_副",
        ],
    },
    {
        "id": "P13",
        "name": "光学（几何光学与波动光学）",
        "scope": "折射定律、全反射临界角、平行玻璃砖/三棱镜、双缝干涉、薄膜干涉与光的偏振",
        "prerequisites": ["P08"],
        "must_memorize": [
            "折射率 n = sin i / sin r = c / v；全反射临界角 sin C = 1/n（必须从光密介质射向光疏介质且 i ≥ C）",
            "红橙黄绿蓝靛紫：频率 f 增大、波长 λ 减小、折射率 n 增大、临界角 C 减小、在同种介质中波速 v 减小",
            "双缝干涉条纹间距 Δx = (L/d)λ；薄膜干涉看等厚条纹，增透膜最小厚度 d = λ_介质 / 4",
        ],
    },
    {
        "id": "P14",
        "name": "热学（分子动理论与热力学）",
        "scope": "油膜法测分子直径、分子力与分子势能、理想气体状态方程、热力学第一与第二定律",
        "prerequisites": ["P06"],
        "must_memorize": [
            "理想气体状态方程 pV/T = C（T 必须用热力学温度 K = t + 273.15）；理想气体内能仅与温度 T 和物质的量有关",
            "热力学第一定律 ΔU = Q + W（吸热 Q>0，外界对气体做功/体积压缩 W>0，升温 ΔU>0）",
            "分子间距 r = r0 时分子力为零、分子势能最小；温度是分子平均动能的唯一标志",
        ],
    },
    {
        "id": "P15",
        "name": "近代物理（光电效应与核物理）",
        "scope": "光电效应方程与遏止电压、玻尔氢原子跃迁、衰变半衰期、质能方程与核反应",
        "prerequisites": ["P09", "P13"],
        "must_memorize": [
            "爱因斯坦光电效应方程 Ek_m = hν - W0 = eUc（最大初动能只与入射光频率有关，与光强无关；光强决定饱和光电流）",
            "氢原子能级 En = E1/n²（E1 = -13.6 eV）；一群处于 n 能级的氢原子向低能级跃迁最多发出 C(n,2) = n(n-1)/2 种光子",
            "α 衰变电荷数-2、质量数-4；β 衰变电荷数+1、质量数不变；半衰期仅由核内部决定，与温度压强化学状态无关",
            "质能方程 ΔE = Δmc²；比结合能越大原子核越稳定（轻核聚变与重核裂变均释放能量）",
        ],
    },
    {
        "id": "P16",
        "name": "高考物理实验与误差分析",
        "scope": "游标卡尺/螺旋测微器读数、纸带逐差法、力学验证实验、伏安法测电阻、测电源电动势与内阻、多用电表",
        "prerequisites": ["P01", "P10"],
        "must_memorize": [
            "读数规则：游标卡尺不估读；螺旋测微器必须估读到 0.001 mm；1/10/100 分度估读到下一位，2/5 分度估读到本位",
            "电流表内外接口诀：大内偏大（测大电阻用内接，测量值偏大）、小外偏小（测小电阻用外接，测量值偏小）",
            "分压与限流选择：要求电压从零调、滑变阻值远小于待测电阻、或限流会超量程时必用分压式（小控大用分压）",
            "测电源 E、r 误差：相对电源内接法 E_测 = E_真、r_测 > r_真；相对电源外接法 E_测 < E_真、r_测 < r_真",
        ],
    },
)

PHYSICS_MODULE_MAP = {m["id"]: m for m in GAOKAO_PHYSICS_MODULES}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> dict | None:
    return extract_json_object(text)


def _local_physics_index(module_id: str) -> list[dict[str, Any]]:
    mod = PHYSICS_MODULE_MAP.get(module_id) or GAOKAO_PHYSICS_MODULES[0]
    topics = [t.strip() for t in re.split(r"[、，,与及和/]", mod["scope"]) if t.strip()]
    entries: list[dict[str, Any]] = []
    for idx, topic in enumerate(topics[:4], 1):
        entries.append({
            "id": f"{module_id}-K-{idx:02d}",
            "module_id": module_id,
            "kind": "knowledge",
            "name": f"{topic}基本概念、公式与适用条件",
            "prerequisites": [],
        })
    for idx, topic in enumerate(topics[:3], 1):
        entries.append({
            "id": f"{module_id}-T-{idx:02d}",
            "module_id": module_id,
            "kind": "technique",
            "name": f"{topic}模型识别与临界分析方法",
            "prerequisites": [f"{module_id}-K-{min(idx, len(topics[:4])):02d}"],
        })
    for idx, memo in enumerate(mod.get("must_memorize") or [], 1):
        entries.append({
            "id": f"{module_id}-M-{idx:02d}",
            "module_id": module_id,
            "kind": "memory",
            "name": memo,
            "prerequisites": [],
        })
    return entries


def _sanitize_svg(svg: str) -> str:
    s = str(svg or "").strip()
    if not s or "<svg" not in s.lower():
        return ""
    s = re.sub(r"<script[\s\S]*?</script>", "", s, flags=re.I)
    s = re.sub(r"<foreignObject[\s\S]*?</foreignObject>", "", s, flags=re.I)
    s = re.sub(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", s, flags=re.I)
    s = re.sub(r"javascript:", "", s, flags=re.I)
    return s


def _phys_svg_braking(v0: int, a: int, t_stop: int, t_ask: int) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 460 190" style="width:100%;max-width:460px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">'
        '<defs><marker id="pArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#1f302b"/></marker></defs>'
        f'<text x="230" y="20" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1f302b">汽车刹车 v–t 示意图（v₀={v0} m/s，a={a} m/s²）</text>'
        '<line x1="56" y1="154" x2="418" y2="154" stroke="#1f302b" stroke-width="1.5" marker-end="url(#pArr)"/>'
        '<line x1="56" y1="154" x2="56" y2="34" stroke="#1f302b" stroke-width="1.5" marker-end="url(#pArr)"/>'
        '<text x="424" y="158" font-size="11.5" fill="#1f302b">t/s</text>'
        '<text x="50" y="42" text-anchor="end" font-size="11.5" fill="#1f302b">v</text>'
        '<polygon points="56,56 260,154 56,154" fill="#dcebdd" opacity="0.65"/>'
        '<line x1="56" y1="56" x2="260" y2="154" stroke="#243d33" stroke-width="2.4"/>'
        '<line x1="260" y1="154" x2="355" y2="154" stroke="#882d21" stroke-width="2.4" stroke-dasharray="5 3"/>'
        f'<text x="50" y="60" text-anchor="end" font-size="11" fill="#1f302b">{v0}</text>'
        f'<text x="260" y="170" text-anchor="middle" font-size="11" fill="#243d33">t_停={t_stop}s</text>'
        f'<text x="355" y="170" text-anchor="middle" font-size="11" fill="#882d21">t={t_ask}s</text>'
        '<text x="135" y="128" font-size="11" fill="#243d33">阴影面积 = 实际位移 x</text>'
        '</svg>'
    )


def _phys_svg_collision(m1: int, v1: int, m2: int) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 155" style="width:100%;max-width:480px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">'
        '<defs><marker id="cArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#243d33"/></marker></defs>'
        '<text x="240" y="20" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1f302b">光滑水平面一维完全非弹性碰撞示意图</text>'
        '<line x1="30" y1="120" x2="450" y2="120" stroke="#1f302b" stroke-width="1.8"/>'
        '<rect x="78" y="76" width="64" height="44" rx="4" fill="#dcebdd" stroke="#243d33" stroke-width="1.6"/>'
        f'<text x="110" y="102" text-anchor="middle" font-size="12" font-weight="700" fill="#1f302b">m₁={m1}kg</text>'
        '<line x1="146" y1="98" x2="212" y2="98" stroke="#243d33" stroke-width="2" marker-end="url(#cArr)"/>'
        f'<text x="179" y="90" text-anchor="middle" font-size="11.5" fill="#243d33">v₁={v1} m/s</text>'
        '<rect x="290" y="76" width="64" height="44" rx="4" fill="#eff2e9" stroke="#365344" stroke-width="1.6"/>'
        f'<text x="322" y="102" text-anchor="middle" font-size="12" font-weight="700" fill="#1f302b">m₂={m2}kg</text>'
        '<text x="322" y="66" text-anchor="middle" font-size="11" fill="#526459">静止 (v₂=0)</text>'
        '<text x="240" y="142" text-anchor="middle" font-size="11" fill="#526459">光滑水平面（动量守恒，碰后共速）</text>'
        '</svg>'
    )


def _phys_svg_circuit(E: int, r: int) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 175" style="width:100%;max-width:420px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">'
        '<text x="210" y="20" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1f302b">闭合电路最大输出功率示意图</text>'
        '<rect x="95" y="46" width="230" height="96" fill="none" stroke="#1f302b" stroke-width="1.6"/>'
        '<!-- 电源 -->'
        '<rect x="86" y="76" width="18" height="36" fill="#fffef9"/>'
        '<line x1="80" y1="86" x2="110" y2="86" stroke="#243d33" stroke-width="2.2"/>'
        '<line x1="87" y1="100" x2="103" y2="100" stroke="#243d33" stroke-width="3.2"/>'
        f'<text x="48" y="96" font-size="11.5" font-weight="700" fill="#243d33">E={E}V</text>'
        f'<text x="48" y="112" font-size="11" fill="#526459">r={r}Ω</text>'
        '<!-- 可变电阻 R -->'
        '<rect x="295" y="74" width="60" height="36" fill="#fffef9"/>'
        '<rect x="309" y="72" width="32" height="44" rx="2" fill="#eff2e9" stroke="#243d33" stroke-width="1.6"/>'
        '<line x1="298" y1="112" x2="352" y2="74" stroke="#882d21" stroke-width="1.6"/>'
        '<text x="360" y="98" font-size="12" font-weight="700" fill="#882d21">R (可变)</text>'
        '<text x="210" y="160" text-anchor="middle" font-size="11" fill="#526459">外电阻 R 连续可调，求电源最大输出功率 P_m</text>'
        '</svg>'
    )


def _phys_svg_projectile(h: int, v0: int) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 460 185" style="width:100%;max-width:460px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">'
        '<defs><marker id="jArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#243d33"/></marker></defs>'
        '<text x="230" y="20" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1f302b">平抛运动轨迹示意图（g = 10 m/s²）</text>'
        '<rect x="36" y="64" width="64" height="90" fill="#eff2e9" stroke="#365344" stroke-width="1.4"/>'
        '<line x1="36" y1="154" x2="425" y2="154" stroke="#1f302b" stroke-width="1.8"/>'
        '<circle cx="100" cy="58" r="6" fill="#243d33"/>'
        '<line x1="106" y1="58" x2="174" y2="58" stroke="#243d33" stroke-width="2" marker-end="url(#jArr)"/>'
        f'<text x="142" y="50" text-anchor="middle" font-size="11.5" font-weight="700" fill="#243d33">v₀={v0} m/s</text>'
        '<path d="M 100 58 Q 250 62, 348 154" fill="none" stroke="#882d21" stroke-width="2.2" stroke-dasharray="5 3"/>'
        '<circle cx="348" cy="154" r="4" fill="#882d21"/>'
        f'<text x="68" y="112" text-anchor="middle" font-size="11.5" fill="#1f302b">h={h}m</text>'
        '<line x1="100" y1="168" x2="348" y2="168" stroke="#526459" stroke-dasharray="3 2"/>'
        '<text x="224" y="180" text-anchor="middle" font-size="11.5" fill="#882d21">水平射程 x = ?</text>'
        '</svg>'
    )


def _generate_verified_physics_exercise(module_id: str, difficulty: int, novelty: int) -> dict[str, Any]:
    """确定性可验算的高考物理经典模型数值题（g 取 10 m/s²，附动态 SVG 模型图）。"""
    rng = random.Random()
    diagram_svg = ""
    if module_id in ("P01", "P03"):
        # 刹车陷阱题：刻意让给定时间大于停止时间
        a = rng.choice([2, 4, 5])
        t_stop = rng.choice([3, 4, 5])
        v0 = a * t_stop
        t_ask = t_stop + rng.choice([1, 2, 3])
        ans = v0 * t_stop // 2
        diagram_svg = _phys_svg_braking(v0, a, t_stop, t_ask)
        stem = f"一辆汽车以初速度 v0 = {v0} m/s 沿平直公路行驶，突然刹车做匀减速直线运动，加速度大小为 a = {a} m/s²。求刹车后 t = {t_ask} s 内汽车的位移大小（单位：m，只填数字）。"
        solution = (
            f"1. 先判刹车停止时间：t_停 = v0 / a = {v0} / {a} = {t_stop} s。\n"
            f"2. 因为 {t_ask} s > {t_stop} s，汽车在 {t_stop} s 时已停下，后续静止。\n"
            f"3. 实际位移 x = v0² / (2a) = {v0}² / (2×{a}) = {ans} m。"
        )
    elif module_id in ("P06", "P07"):
        # 一维完全非弹性碰撞动能损失
        m1 = rng.choice([2, 4])
        m2 = rng.choice([2, 4])
        v1 = rng.choice([6, 8, 12])
        # 确保结果是整数
        while (m1 * m2 * v1 * v1) % (2 * (m1 + m2)) != 0:
            v1 += 2
        loss = (m1 * m2 * v1 * v1) // (2 * (m1 + m2))
        diagram_svg = _phys_svg_collision(m1, v1, m2)
        stem = f"光滑水平面上，质量 m1 = {m1} kg 的物块以 v1 = {v1} m/s 撞向静止的质量 m2 = {m2} kg 的物块，碰后粘在一起共同运动。求碰撞过程中系统损失的机械能（单位：J，只填数字）。"
        solution = (
            f"1. 动量守恒：m1v1 = (m1+m2)v_共。\n"
            f"2. 运用完全非弹性碰撞二级结论：ΔEk = ½ · (m1m2/(m1+m2)) · v1² = ½ × ({m1}×{m2}/{m1+m2}) × {v1}² = {loss} J。"
        )
        ans = loss
    elif module_id in ("P09", "P10", "P11", "P12"):
        # 电源最大输出功率
        r = rng.choice([1, 2, 3, 4])
        k = rng.choice([2, 3, 4])
        E = 2 * r * k
        ans = (E * E) // (4 * r)
        diagram_svg = _phys_svg_circuit(E, r)
        stem = f"一电源电动势 E = {E} V，内阻 r = {r} Ω，外接可变纯电阻 R。求该电源能获得的最大输出功率（单位：W，只填数字）。"
        solution = (
            f"1. 电源最大输出功率条件：当外电阻 R = r = {r} Ω 时输出功率最大。\n"
            f"2. P_m = E² / (4r) = {E}² / (4×{r}) = {ans} W。"
        )
    else:
        # 平抛水平射程（g = 10 m/s²）
        t = rng.choice([2, 3, 4])
        h = 5 * t * t
        v0 = rng.choice([6, 8, 10, 12, 15])
        ans = v0 * t
        diagram_svg = _phys_svg_projectile(h, v0)
        stem = f"从距水平地面高度 h = {h} m 处以初速度 v0 = {v0} m/s 水平抛出一小球（不计空气阻力，取 g = 10 m/s²）。求小球落地点与抛出点的水平距离（单位：m，只填数字）。"
        solution = (
            f"1. 竖直方向自由落体：h = ½gt² ⇒ t = √(2×{h}/10) = {t} s。\n"
            f"2. 水平方向匀速：x = v0·t = {v0} × {t} = {ans} m。"
        )

    return {
        "id": f"pex_{uuid.uuid4().hex[:10]}",
        "module_id": module_id,
        "difficulty": int(difficulty),
        "novelty": int(novelty),
        "verified": True,
        "source": "verified_local",
        "stem": stem,
        "diagram_svg": diagram_svg,
        "expected_answer": str(ans),
        "solution": solution,
        "created_at": _now_iso(),
        "submitted": False,
        "user_answer": "",
        "user_process": "",
        "is_correct": None,
        "process_feedback": "",
        "disputed": False,
        "teacher_confirmed": False,
    }


def _norm_phys_answer(s: str) -> str:
    """规范化物理答案：仅去除数值后的常见单位后缀与标点空格，不误删选择题选项或公式字母。"""
    t = re.sub(r"[\s，,。；;]", "", str(s or "").strip())
    # 仅当以数字开头时，剥离末尾常见单位（如 10m/s, 5N, 20J, 3A, 4V, 2Ω, 6W）
    if re.match(r"^[+-]?\d+(?:\.\d+)?", t):
        t = re.sub(r"(?:m/s\^?2|m/s|km/h|rad/s|[NnJjWwVvAaΩs]|kg|m)$", "", t)
    return t.lower()


class GaokaoPhysicsStore:
    """高考物理持久化存储：P01–P16 索引、必背掌握状态、双轴练题与过程评估。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir)
        self.course_dir = os.path.join(self.data_dir, "course")
        self.path = os.path.join(self.course_dir, "gaokao_physics_state.json")
        self._lock = threading.RLock()
        self._state = self._load()

    @staticmethod
    def _default_state() -> dict[str, Any]:
        return {
            "version": 1,
            "selected_module": "P03",
            "difficulty_target": 25,
            "novelty_target": 20,
            "module_targets": {},
            "basic_mode": False,
            "basic_coverage": {},
            "indexes": {},
            "memorized_ids": [],
            "exercises": {},
            "history": [],
        }

    def _load(self) -> dict[str, Any]:
        st = self._default_state()
        if not os.path.isfile(self.path):
            return st
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                sel = str(raw.get("selected_module") or "P03")
                st["selected_module"] = sel if sel in PHYSICS_MODULE_MAP else "P03"
                st["difficulty_target"] = max(0, min(100, int(raw.get("difficulty_target", 25))))
                st["novelty_target"] = max(0, min(100, int(raw.get("novelty_target", 20))))
                if isinstance(raw.get("module_targets"), dict):
                    st["module_targets"] = copy.deepcopy(raw["module_targets"])
                st["basic_mode"] = bool(raw.get("basic_mode", False))
                if isinstance(raw.get("basic_coverage"), dict):
                    st["basic_coverage"] = dict(raw.get("basic_coverage"))
                if isinstance(raw.get("indexes"), dict):
                    st["indexes"] = copy.deepcopy(raw["indexes"])
                if isinstance(raw.get("memorized_ids"), list):
                    st["memorized_ids"] = [str(x) for x in raw["memorized_ids"] if x]
                if isinstance(raw.get("exercises"), dict):
                    st["exercises"] = copy.deepcopy(raw["exercises"])
                if isinstance(raw.get("history"), list):
                    st["history"] = copy.deepcopy(raw["history"][-200:])
        except Exception:
            pass
        return st

    def _save(self):
        os.makedirs(self.course_dir, exist_ok=True)
        tmp = f"{self.path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._state, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def set_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "P03")
        if mid not in PHYSICS_MODULE_MAP:
            mid = "P03"
        with self._lock:
            self._state["selected_module"] = mid
            self._save()
        return self.snapshot()

    def toggle_memorized(self, entry_id: str) -> dict[str, Any]:
        eid = str(entry_id or "").strip()
        if not eid:
            return self.snapshot()
        with self._lock:
            mems = list(self._state.get("memorized_ids") or [])
            if eid in mems:
                mems.remove(eid)
            else:
                mems.append(eid)
            self._state["memorized_ids"] = mems
            self._save()
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            sel = self._state["selected_module"]
            hist = self._state["history"]
            mod_hist = [h for h in hist if h.get("module_id") == sel]
            correct_cnt = sum(1 for h in mod_hist if h.get("is_correct") is True and not h.get("disputed"))
            total_cnt = sum(1 for h in mod_hist if not h.get("disputed"))
            cur_idx = self._state["indexes"].get(sel)
            if cur_idx is None:
                cur_idx = {"module_id": sel, "version": "", "source": "none", "entries": []}
            cur_d, cur_n = module_targets(self._state, sel)
            return {
                "selected_module": sel,
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": [
                    {"id": m["id"], "name": m["name"], "scope": m["scope"], "prerequisites": m["prerequisites"]}
                    for m in GAOKAO_PHYSICS_MODULES
                ],
                "current_index": copy.deepcopy(cur_idx),
                "memorized_ids": list(self._state.get("memorized_ids") or []),
                "current_exercise": copy.deepcopy(self._state["exercises"].get(sel)),
                "exercise_queue": copy.deepcopy((self._state.get("exercise_queue") or {}).get(sel) or []),
                "stats": {
                    "module_attempts": total_cnt,
                    "module_correct": correct_cnt,
                    "total_attempts": len(hist),
                },
            }

    def generate_index(self, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        mod = PHYSICS_MODULE_MAP[mid]
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        sys_p = (
            "你是资深高考物理教研员。请依据《普通高中物理课程标准（2017年版2020年修订）》为指定模块生成 JSON："
            '{"entries":[{"id":"P03-K-01","module_id":"P03","kind":"knowledge|technique|memory","name":"...","prerequisites":[]}],"expressions":["Δ","θ","μ","ω","π","√","±","≤","≥","→","∝","⊥"]}。'
            "要求：1) knowledge 至少 4 条（核心概念/公式与适用条件）；"
            "2) technique 至少 3 条（典型物理模型与分析方法）；"
            "3) memory 至少 4 条（必须背熟的二级结论、临界条件、口诀或易错警示，必须写清适用边界）；"
            "4) expressions 提供 8–14 个本章节解题最常用的纯符号（仅输出纯符号本身，如 Δ、θ、μ、ω、λ、Ω、√、±、≤、≥、→，严禁带具体变量字母或完整公式，如不要写 F=ma 或 ΔE_k）。"
        )
        usr_p = f"模块：{mid} {mod['name']}\n范围：{mod['scope']}"
        raw = call_model_text(profile, sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        entries: list[dict[str, Any]] = []
        expressions: list[str] = []
        if obj and isinstance(obj.get("entries"), list):
            for i, e in enumerate(obj["entries"][:20], 1):
                if isinstance(e, dict) and str(e.get("name") or "").strip():
                    k = str(e.get("kind") or "knowledge")
                    if k not in ("knowledge", "technique", "memory"):
                        k = "knowledge"
                    pfx = {"knowledge": "K", "technique": "T", "memory": "M"}[k]
                    entries.append({
                        "id": str(e.get("id") or f"{mid}-{pfx}-{i:02d}"),
                        "module_id": mid,
                        "kind": k,
                        "name": str(e["name"]).strip()[:200],
                        "prerequisites": list(e.get("prerequisites") or []),
                    })
        if obj and isinstance(obj.get("expressions"), list):
            expressions = [str(x).strip()[:40] for x in obj["expressions"][:16] if str(x or "").strip()]
        if not entries:
            raise RuntimeError("模型返回内容无法解析为合法的物理索引 JSON，请重试。")

        idx_obj = {"module_id": mid, "version": _now_iso(), "source": "ai", "entries": entries, "expressions": expressions}
        with self._lock:
            self._state["indexes"][mid] = idx_obj
            self._save()
        return copy.deepcopy(idx_obj)

    def set_basic_mode(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._state["basic_mode"] = bool(enabled)
            self._save()
        return self.snapshot()

    def set_targets(self, *, difficulty: int | None = None, novelty: int | None = None, module_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            mid = module_id if (module_id in PHYSICS_MODULE_MAP) else (self._state.get("selected_module") or "P03")
            d, n = update_module_targets(self._state, mid, difficulty=difficulty, novelty=novelty)
            self._state["difficulty_target"] = d
            self._state["novelty_target"] = n
            self._save()
        return self.snapshot()

    def generate_exercise(self, module_id: str, *, profile: dict | None = None, difficulty: int | None = None, novelty: int | None = None, keep_current: bool = False) -> dict[str, Any]:
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        with self._lock:
            basic_mode = bool(self._state.get("basic_mode", False))
            mod_d, mod_n = module_targets(self._state, mid)
            base_diff = int(difficulty) if difficulty is not None else mod_d
            base_nov = int(novelty) if novelty is not None else mod_n
            diff = min(35, max(0, min(100, base_diff))) if basic_mode else max(0, min(100, base_diff))
            nov = min(25, max(0, min(100, base_nov))) if basic_mode else max(0, min(100, base_nov))
            idx_entries = list((self._state.get("indexes") or {}).get(mid, {}).get("entries") or [])
            cov = dict(self._state.get("basic_coverage") or {})
            recent_stems = list((self._state.get("recent_stems") or {}).get(mid) or [])
            cur_ex = (self._state.get("exercises") or {}).get(mid)
            if isinstance(cur_ex, dict) and cur_ex.get("stem"):
                recent_stems.append(str(cur_ex["stem"]))
            for q_ex in ((self._state.get("exercise_queue") or {}).get(mid) or []):
                if isinstance(q_ex, dict) and q_ex.get("stem"):
                    recent_stems.append(str(q_ex["stem"]))
        basic_target_id, basic_target_text, cov_done, cov_total = pick_next_basic_item(idx_entries, cov) if basic_mode else ("", "", 0, 0)
        dedup_hint = format_dedup_hint(recent_stems)

        mod = PHYSICS_MODULE_MAP[mid]
        sys_p = (
            "你是高考物理命题专家。请严格输出 JSON："
            '{"stem":"题干（写明物理量与 g=10m/s² 等条件）",'
            '"diagram_spec":"推荐！结构化配图 JSON：图像题用 {type:\'xy_plot\',title,x_label,y_label,series:[{name,points:[[x,y],...]}],markers:[{x,y,label}]}；'
            '力学/电磁场景图用 {type:\'physics_scene\',title,elements:[{type:\'ground\'|\'incline\'|\'block\'|\'circle\'|\'vector\'|\'field_region\'|\'line\'|\'text\', ...}]}",'
            '"diagram_svg":"可选兜底：复杂电路/光路等可输出干净 inline <svg viewBox=\\"0 0 460 185\\">...</svg>（不含 script）",'
            '"expected_answer":"简明标准答案","solution":"分步解析（点明所用模型、临界条件或二级结论）"}。'
        )
        usr_p = (
            f"模块：{mid} {mod['name']}（{mod['scope']}）。\n"
            f"{format_axis_rubric(diff, nov, basic_mode=basic_mode)}"
            + (f"\n【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】本题优先考查以下尚未练熟的基础规律/结论：{basic_target_text}" if basic_target_text else "")
            + dedup_hint
        )
        raw = call_model_text(profile, sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        if not (obj and str(obj.get("stem") or "").strip() and str(obj.get("expected_answer") or "").strip()):
            raise RuntimeError("模型返回内容无法解析为合法物理题目 JSON，请重试。")
        ex = {
            "id": f"pex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "difficulty": diff,
            "novelty": nov,
            "verified": True,
            "source": "ai",
            "stem": str(obj["stem"]).strip(),
            "diagram_svg": render_diagram(obj.get("diagram_spec"), str(obj.get("diagram_svg") or "")),
            "expected_answer": str(obj["expected_answer"]).strip(),
            "solution": str(obj.get("solution") or "").strip(),
            "created_at": _now_iso(),
            "submitted": False,
            "user_answer": "",
            "user_process": "",
            "is_correct": None,
            "process_feedback": "",
            "disputed": False,
            "teacher_confirmed": False,
            "basic_target_id": basic_target_id,
        }

        with self._lock:
            cur_existing = (self._state.get("exercises") or {}).get(mid)
            if keep_current and isinstance(cur_existing, dict) and cur_existing.get("stem"):
                self._state.setdefault("exercise_queue", {}).setdefault(mid, []).append(ex)
            else:
                self._state["exercises"][mid] = ex
            rs = self._state.setdefault("recent_stems", {}).setdefault(mid, [])
            rs.append(ex["stem"][:120])
            self._state["recent_stems"][mid] = rs[-8:]
            self._save()
        return copy.deepcopy(ex)

    def next_exercise(self, module_id: str) -> dict[str, Any] | None:
        """从待练队列取出下一题并设为当前题；队列为空时返回 None。"""
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        with self._lock:
            q = self._state.setdefault("exercise_queue", {}).setdefault(mid, [])
            if not q:
                return None
            next_ex = q.pop(0)
            self._state["exercises"][mid] = next_ex
            self._save()
            return copy.deepcopy(next_ex)

    def confirm_exercise(self, module_id: str, exercise_id: str = "") -> dict[str, Any] | None:
        """持久化标记当前题已由教师确认通过，避免切换界面后丢失「下一题」状态。"""
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        with self._lock:
            ex = (self._state.get("exercises") or {}).get(mid)
            if not isinstance(ex, dict):
                return None
            if exercise_id and str(ex.get("id") or "") != str(exercise_id):
                return None
            ex["teacher_confirmed"] = True
            self._save()
            return copy.deepcopy(ex)

    def submit_exercise(self, module_id: str, *, answer: str, process: str = "", evaluator_profile: dict | None = None) -> dict[str, Any]:
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("当前模块没有进行中的物理题，请先生成一道题。")
            ex = copy.deepcopy(ex)

        ans_clean = str(answer or "").strip()
        if not ans_clean:
            raise ValueError("请输入答案。")
        is_ok = _norm_phys_answer(ans_clean) == _norm_phys_answer(ex.get("expected_answer", ""))
        feedback = ""
        if process.strip() and evaluator_profile:
            try:
                sys_p = "你是高考物理过程评估教师。请结合学生解题过程，简明点评模型识别、受力/能量/动量规律选择、临界条件与易错点（200字以内）。"
                usr_p = f"题干：{ex['stem']}\n标准答案：{ex['expected_answer']}\n学生答案：{ans_clean}\n学生过程：{process[:2000]}"
                feedback = call_model_text(evaluator_profile, sys_p, [{"role": "user", "content": usr_p}])
            except Exception:
                feedback = ""

        ex["submitted"] = True
        ex["user_answer"] = ans_clean
        ex["user_process"] = str(process or "")[:6000]
        ex["is_correct"] = is_ok
        ex["process_feedback"] = feedback
        with self._lock:
            if not self._state.get("basic_mode", False):
                d, n = update_module_targets(self._state, mid, is_correct=bool(is_ok))
                self._state["difficulty_target"] = d
                self._state["novelty_target"] = n
            tid = str(ex.get("basic_target_id") or "").strip()
            if tid:
                cov = self._state.setdefault("basic_coverage", {})
                cov[tid] = int(cov.get(tid, 0) or 0) + 1
            self._state["exercises"][mid] = ex
            self._state["history"].append({
                "id": ex["id"],
                "module_id": mid,
                "is_correct": is_ok,
                "difficulty": ex.get("difficulty", 50),
                "novelty": ex.get("novelty", 50),
                "disputed": False,
                "at": _now_iso(),
            })
            self._state["history"] = self._state["history"][-200:]
            self._save()
        return copy.deepcopy(ex)

    def dispute_exercise(self, module_id: str) -> dict[str, Any]:
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("没有可标记异议的题目。")
            ex["disputed"] = True
            for h in self._state["history"]:
                if h.get("id") == ex.get("id"):
                    h["disputed"] = True
            self._save()
            return copy.deepcopy(ex)
