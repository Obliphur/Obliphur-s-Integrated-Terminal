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

from i18n import tr

from ai_assist.quality import practice_profile
from .course_ai import call_model_text
from .diagram_renderer import render_diagram
from .gaokao_rubric import (
    EXERCISE_JSON_RULE, EXERCISE_JSON_RULE_NO_SOLUTION, GENERATOR_SKIP_SOLUTION_HINT,
    exercise_answer, question_metadata,
    extract_json_object, format_axis_rubric,
    clean_question_prompt, question_text,
    parse_eval_verdict,
    planned_coverage, practice_hint, record_practice_result, remember_exercise, restore_practice_state,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .competency_framework import extract_competency_evidence
from .gaokao_base import GaokaoSingleSubjectStore, guard_submission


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


_PHYS_UNIT_RE = re.compile(
    r"(?:kg[·\*\.]m/s|m/s(?:²|\^?2)|km/h|rad/s|m/s|kW[·\*\.]h|N[·\*\.]s|N[·\*\.]m|"
    r"MHz|kHz|Hz|MeV|keV|eV|MPa|kPa|Pa|Wb|mol|kJ|kW|kV|mA|μA|uA|mV|cm|mm|km|nm|μm|um|kg|°|"
    r"[NnJjWwVvAaΩsTKmgC])$"
)


def _norm_phys_answer(s: str) -> str:
    """规范化物理答案：按最长优先去除数值后的常见物理单位与标点空格，不误伤选择题字母。"""
    t = re.sub(r"\s+", "", str(s or "")).replace("，", ",").replace("；", ";").rstrip("。")
    # 仅当以数字开头时，按最长单位优先剥离末尾常见单位（如 10m/s², 5cm, 50Hz, 20J）
    if re.match(r"^[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", t):
        t = _PHYS_UNIT_RE.sub("", t)
    elif re.match(r"^[A-Ga-g]+[\.\)]?$", t):
        t = t.rstrip(".)")
    return t.lower()


def _extract_phys_unit(s: str) -> str:
    """提取数值答案末尾显式物理单位（保留大小写以区分 mA/MA、km/mm 等量级）。"""
    t = re.sub(r"\s+", "", str(s or "")).replace("，", ",").replace("；", ";").rstrip("。")
    t = t.replace("^2", "²").replace("^3", "³").replace("·", "*").replace("μ", "u")
    if not re.match(r"^[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", t):
        return ""
    m = _PHYS_UNIT_RE.search(t)
    return m.group(0) if m else ""


def _phys_answers_match(user_ans: str, expected_ans: str) -> bool:
    """物理答案快速比对：单位不一致（含一方带单位一方不带）时拒绝误判相等。"""
    u1 = _extract_phys_unit(user_ans)
    u2 = _extract_phys_unit(expected_ans)
    if u1 != u2:
        return False
    return _norm_phys_answer(user_ans) == _norm_phys_answer(expected_ans)


class GaokaoPhysicsStore(GaokaoSingleSubjectStore):
    """高考物理持久化存储：P01–P16 索引、必背掌握状态、双轴练题与过程评估。"""

    course_id = "physics"
    legacy_filename = "gaokao_physics_state.json"
    modules_tuple = GAOKAO_PHYSICS_MODULES
    default_module_id = "P03"
    subject_label = "高考物理"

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
            "lesson_progress": {},
            "exercises": {},
            "history": [],
            "wrong_book": [],
        }

    def _normalize_state(self, raw: dict[str, Any]) -> dict[str, Any]:
        st = self._default_state()
        if not isinstance(raw, dict):
            return st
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
        restore_practice_state(st, raw)
        if isinstance(raw.get("history"), list):
            st["history"] = copy.deepcopy(raw["history"][-200:])
        self._normalize_wrong_book(st, raw)
        self._normalize_lesson_progress(st, raw)
        return st

    def set_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "").strip().upper()
        if mid not in PHYSICS_MODULE_MAP:
            raise ValueError(f"无效的高考物理模块编号：{mid or '(空)'}")
        with self._lock:
            from .course_sync import touch_setting_mt
            self._state["selected_module"] = mid
            touch_setting_mt(self._state, "selected_module")
            self._save()
        return self.snapshot()

    def toggle_memorized(self, entry_id: str) -> dict[str, Any]:
        eid = str(entry_id or "").strip()
        if not eid:
            raise ValueError("必背条目编号不能为空")
        with self._lock:
            mems = list(self._state.get("memorized_ids") or [])
            if eid not in mems and not self.is_memory_item(eid, self._state.get("selected_module")):
                raise ValueError(f"无效的必背条目编号：{eid}")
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
            wb_cnt, wb_due, wb_list = self._wrong_book_stats()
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
                "course_track": self._course_track_unlocked(sel),
                "current_exercise": copy.deepcopy(self._state["exercises"].get(sel)),
                "exercise_queue": copy.deepcopy(self._pending_queue(sel)),
                "stats": {
                    "module_attempts": total_cnt,
                    "module_correct": correct_cnt,
                    "total_attempts": sum(1 for h in hist if isinstance(h, dict) and not h.get("disputed")),
                    "wrong_book_count": wb_cnt,
                    "wrong_book_due": wb_due,
                },
                "wrong_book": wb_list,
            }

    def generate_index(self, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        mod = PHYSICS_MODULE_MAP[mid]
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        sys_p = (
            "你是资深高考物理教研员。请依据《普通高中物理课程标准（2017年版2020年修订）》按「由浅入深、前后衔接的连续课时」顺序为指定模块生成 JSON："
            '{"entries":[{"id":"P03-K-01","module_id":"P03","kind":"knowledge|technique|memory","name":"...","goal":"本节学习目标(15-30字)","pitfall":"常见易错边界","prerequisites":[]}],"expressions":["Δ","θ","μ","ω","π","√","±","≤","≥","→","∝","⊥"]}。'
            "要求：1) knowledge 与 technique 按教学先后顺序排列（前置核心规律 → 经典物理模型与分析方法），knowledge 至少 3 条、technique 至少 3 条；"
            "2) memory 至少 4 条（必须背熟的二级结论、临界条件、口诀或易错警示，必须写清适用边界，系统会自动将其打包为专门必背课时）；"
            "3) expressions 提供 8–14 个本章节解题最常用的纯符号（仅输出纯符号本身，如 Δ、θ、μ、ω、λ、Ω、√、±、≤、≥、→，严禁带具体变量字母或完整公式，如不要写 F=ma 或 ΔE_k）。"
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
                        "goal": str(e.get("goal") or "").strip()[:160],
                        "pitfall": str(e.get("pitfall") or "").strip()[:240],
                        "prerequisites": list(e.get("prerequisites") or []),
                    })
        if obj and isinstance(obj.get("expressions"), list):
            expressions = [str(x).strip()[:40] for x in obj["expressions"][:16] if str(x or "").strip()]
        if not entries:
            raise RuntimeError("模型返回内容无法解析为合法的物理索引 JSON，请重试。")

        idx_obj = {"module_id": mid, "version": _now_iso(), "source": "ai", "entries": entries, "expressions": expressions}
        with self._lock:
            old_idx = self._state.get("indexes", {}).get(mid) or {}
            self._reset_progress_for_changed_lessons_unlocked(mid, old_idx.get("entries") or [], entries)
            self._state["indexes"][mid] = idx_obj
            self._save()
        return copy.deepcopy(idx_obj)

    def generate_exercise(self, module_id: str, *, profile: dict | None = None, image_gen_profile: dict | None = None, difficulty: int | None = None, novelty: int | None = None, keep_current: bool = False, question_prompt: str = "", competency_prompt: str = "", learner_context: str = "", generate_solution: bool = True) -> dict[str, Any]:
        question_prompt = clean_question_prompt(question_prompt)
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
            idx_entries = self._module_raw_entries(mid)
            cov = planned_coverage(self._state, mid)
            dedup_hint = practice_hint(self._state, mid, question_prompt)
        pref_ids = self.completed_lesson_item_ids(mid) if basic_mode else None
        basic_target_id, basic_target_text, cov_done, cov_total = (
            pick_next_basic_item(idx_entries, cov, preferred_ids=pref_ids) if basic_mode else ("", "", 0, 0)
        )

        mod = PHYSICS_MODULE_MAP[mid]
        json_rule = EXERCISE_JSON_RULE if generate_solution else EXERCISE_JSON_RULE_NO_SOLUTION
        sys_p = (
            "你是高考物理命题专家。请严格输出 JSON："
            '{"stem":"题干（写明物理量与 g=10m/s² 等条件）",'
            '"diagram_spec":"推荐！结构化配图 JSON：图像题用 {type:\'xy_plot\',title,x_label,y_label,series:[{name,points:[[x,y],...]}],markers:[{x,y,label}]}；'
            '力学/电磁场景图用 {type:\'physics_scene\',title,elements:[{type:\'ground\'|\'incline\'|\'block\'|\'circle\'|\'vector\'|\'field_region\'|\'line\'|\'text\', ...}]}; '
            '电路图用 {type:\'physics_circuit\',components:[{id,type:\'battery\'|\'resistor\'|\'rheostat\'|\'lamp\'|\'ammeter\'|\'voltmeter\'|\'switch\'|\'capacitor\'|\'diode\',x,y,orientation,label}],wires:[{from:\'A.left\',to:\'B.right\',via:[[x,y]]}]}; '
            '光学用 {type:\'thin_lens\'|\'optics_mirror\'|\'optics_refraction\',f,u,h,n1,n2,...}",'
            '"diagram_svg":"可选兜底：复杂电路/光路等可输出干净 inline <svg viewBox=\\"0 0 460 185\\">...</svg>（不含 script）",'
            + ('"answer":"简明标准答案","solution":"分步解析（点明所用模型、临界条件或二级结论）"}。' if generate_solution
               else '"answer":"简明标准答案"}。')
            + ("" if generate_solution else GENERATOR_SKIP_SOLUTION_HINT)
        )
        usr_p = (
            f"模块：{mid} {mod['name']}（{mod['scope']}）。\n"
            f"{format_axis_rubric(diff, nov, basic_mode=basic_mode)}"
            + (f"\n【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】本题优先考查以下尚未练熟的基础规律/结论：{basic_target_text}" if basic_target_text else "")
            + dedup_hint
        )
        from .question_images import materialize_question_image, question_image_prompt_instruction
        img_note = question_image_prompt_instruction(bool(image_gen_profile), has_diagram_tools=True)
        if img_note:
            usr_p += "\n\n" + img_note
        user_data_ctx = self._compose_generation_learner_context(mid, learner_context)
        if user_data_ctx:
            usr_p += user_data_ctx
        if competency_prompt:
            usr_p += "\n\n" + str(competency_prompt).strip()
        usr_p += "\n\n" + json_rule
        raw = call_model_text(practice_profile(profile, diff, nov, prompt=question_prompt), sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        answer = exercise_answer(obj)
        try:
            qmeta = question_metadata(obj)
        except ValueError as exc:
            raise RuntimeError(f"模型返回题型属性无效：{exc}") from exc
        if not (obj and str(obj.get("stem") or "").strip() and answer and (generate_solution is False or str(obj.get("solution") or "").strip())):
            raise RuntimeError("模型返回内容无法解析为合法物理题目 JSON，请重试。")
        diagram_svg = render_diagram(obj.get("diagram_spec"), str(obj.get("diagram_svg") or ""))
        q_refs, q_fallback = materialize_question_image(
            obj,
            diagram_svg=diagram_svg,
            image_gen_profile=image_gen_profile,
            media_store=getattr(self, "_media_store", None),
            subject=self.course_id,
        )
        ex = {
            "id": f"pex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "difficulty": diff,
            "novelty": nov,
            "verified": False,
            "source": "ai",
            **qmeta,
            "stem": str(obj["stem"]).strip(),
            "diagram_svg": diagram_svg,
            "expected_answer": answer,
            "solution": str(obj.get("solution") or "").strip() if generate_solution else "",
            "created_at": _now_iso(),
            "submitted": False,
            "user_answer": "",
            "user_process": "",
            "is_correct": None,
            "process_feedback": "",
            "disputed": False,
            "teacher_confirmed": False,
            "basic_mode": basic_mode,
            "basic_target_id": basic_target_id,
            "question_prompt": question_prompt,
        }
        if q_refs:
            ex["question_image_refs"] = q_refs
        elif q_fallback:
            ex["question_images"] = q_fallback
        if isinstance(obj.get("assessment_plan"), list):
            ex["assessment_plan"] = copy.deepcopy(obj["assessment_plan"])

        with self._lock:
            cur_existing = (self._state.get("exercises") or {}).get(mid)
            if keep_current and isinstance(cur_existing, dict) and cur_existing.get("stem"):
                self._state.setdefault("exercise_queue", {}).setdefault(mid, []).append(ex)
            else:
                self._state["exercises"][mid] = ex
            remember_exercise(self._state, ex)
            self._save()
        return copy.deepcopy(ex)

    @guard_submission
    def submit_exercise(
        self,
        module_id: str,
        *,
        answer: str = "",
        process: str = "",
        exercise_id: str = "",
        evaluator_profile: dict | None = None,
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
        mid = module_id if module_id in PHYSICS_MODULE_MAP else "P03"
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("当前模块没有进行中的物理题，请先生成一道题。")
            if exercise_id and ex.get("id") != exercise_id:
                raise ValueError(tr("当前题目已切换，请重新作答。"))
            ex = copy.deepcopy(ex)

        ans_clean = str(answer or "").strip()
        g_proto = str((evaluator_profile or {}).get("protocol") or "openai").strip().lower() or "openai"
        g_model = str((evaluator_profile or {}).get("model") or "")
        img_pack = self._prepare_submission_inputs(
            image_data_url=image_data_url, image_data_urls=image_data_urls, image_meta=image_meta,
            image_refs=image_refs, prev_image_data_url=prev_image_data_url,
            prev_image_ref=prev_image_ref, enhance=enhance, prefer=prefer,
            protocol=g_proto, model=g_model,
        )
        has_images = bool(img_pack["urls"] or img_pack["hashes"])
        if not ans_clean and not has_images:
            raise ValueError("请上传作答图片或填写文字答案。")
        if has_images and not evaluator_profile and not secondary_profiles:
            raise ValueError("图片作答需要配置支持视觉的阅卷模型，本次作答未计入结果。")
        submission_mode = ("image_with_text" if ans_clean else "image_only") if has_images else "text_only"
        if has_images:
            from .vision_pipeline import grade_multimodal
            g_prof = practice_profile(evaluator_profile, question=ex, has_images=True, image_count=len(img_pack["urls"])) if evaluator_profile else None
            prefer_note = self._prefer_note(img_pack.get("prefer", ""))
            comp_prompt_eff = str(grading_competency_prompt or "").strip()
            if prefer_note:
                comp_prompt_eff = f"{comp_prompt_eff}\n{prefer_note}".strip()
            q_urls, q_metas = self._load_exercise_question_images(ex, protocol=g_proto, model=g_model)
            res = grade_multimodal(
                subject_id=self.course_id,
                question_text=question_text(ex),
                expected_answer=str(ex.get("expected_answer") or ""),
                solution=str(ex.get("solution") or ""),
                user_answer=ans_clean,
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
                    current = self._state["exercises"].get(mid)
                    if not current or current.get("id") != ex["id"]:
                        raise ValueError(tr("当前题目已切换，请重新作答。"))
                    return self._persist_pending_vision_unlocked(
                        current, res, submission_mode=submission_mode,
                        img_pack=img_pack, upload_ms=upload_ms, is_retry=is_retry,
                    )
            is_ok = bool(res["passed"])
            feedback = str(res.get("feedback") or "")
            comp_evidence = extract_competency_evidence(res.get("raw") or "") if grading_competency_prompt else []
            user_process = str(process or "")[:6000]
            fp = f"{ans_clean}\u241f{user_process.strip()}\u241f{','.join(img_pack['hashes'])}"
            with self._lock:
                current = self._state["exercises"].get(mid)
                if not current or current.get("id") != ex["id"]:
                    raise ValueError(tr("当前题目已切换，请重新作答。"))
                was_submitted = bool(current.get("submitted")) and not is_retry
                self._apply_vision_fields(current, res, submission_mode=submission_mode, img_pack=img_pack, upload_ms=upload_ms, is_retry=is_retry)
                if not was_submitted and not current.get("disputed"):
                    record_practice_result(self._state, mid, current, is_ok)
                    fe = res.get("first_error") or {}
                    self._record_wrong_book(
                        mid, current, is_ok,
                        user_answer=ans_clean or str(res.get("recognized_answer") or "[图片作答]"),
                        feedback=feedback,
                        submission_mode=submission_mode,
                        recognized_answer=str(res.get("recognized_answer") or ""),
                        image_count=len(img_pack["hashes"]),
                        image_hashes=img_pack["hashes"],
                        user_image_refs=img_pack["refs"],
                        annotation_overlay=str(current.get("annotation_overlay") or ""),
                        first_error_summary=str(fe.get("anchor_text") or fe.get("error_type") or ""),
                        sub_tags=res.get("sub_tags") or [],
                        consensus_state=str(res.get("consensus_state") or ""),
                        transcription=str(res.get("transcription") or ""),
                        is_retry=is_retry,
                    )
                if not was_submitted or is_retry:
                    current.update(
                        submitted=True, user_answer=ans_clean, _submitted_answer=ans_clean,
                        _submitted_fingerprint=fp, user_process=user_process,
                        is_correct=is_ok, process_feedback=feedback, verdict=res["verdict"],
                    )
                    if comp_evidence:
                        current["competency_evidence"] = comp_evidence
                    self._save()
                return copy.deepcopy(current)
        is_ok = _phys_answers_match(ans_clean, ex.get("expected_answer", ""))
        feedback = ""
        ai_verdict = False
        comp_evidence: list[dict[str, Any]] = []
        comp_prompt = str(grading_competency_prompt or "").strip()
        eval_err = ""
        if (process.strip() or not is_ok or ex.get("question_type") == "open_ended" or comp_prompt) and evaluator_profile:
            try:
                sys_p = (
                    "你是高考物理过程评估教师。请结合学生解题过程，简明点评模型识别、受力/能量/动量规律选择、临界条件与易错点（200字以内）。"
                    "（数值/单位等价表达亦判通过。）"
                )
                if comp_prompt:
                    sys_p += comp_prompt
                else:
                    sys_p += "请先在第一行给出结论（PASS 或 NEEDS_WORK），再写点评。"
                usr_p = f"题干：{question_text(ex)}\n标准答案：{ex['expected_answer']}\n学生答案：{ans_clean}\n学生过程：{process[:2000]}"
                raw_fb = self._call_evaluator_with_question_images(
                    practice_profile(evaluator_profile, question=ex),
                    sys_p,
                    usr_p,
                    ex,
                    json_output=bool(comp_prompt),
                    call_fn=call_model_text,
                )
                verdict, feedback = parse_eval_verdict(raw_fb)
                if verdict is not None:
                    is_ok = verdict
                    ai_verdict = True
                if comp_prompt:
                    comp_evidence = extract_competency_evidence(raw_fb)
            except Exception as exc:
                feedback = ""
                eval_err = str(exc).strip()[:160]
        else:
            eval_err = ""

        if ex.get("question_type", "open_ended") == "open_ended" and not ai_verdict:
            detail = f"（{eval_err}）" if eval_err else ""
            raise ValueError(f"主观题未获得有效 AI 判定{detail}，本次作答未计入结果；请检查阅卷模型后重试。")
        user_process = str(process or "")[:6000]
        with self._lock:
            current = self._state["exercises"].get(mid)
            if not current or current.get("id") != ex["id"]:
                raise ValueError(tr("当前题目已切换，请重新作答。"))
            was_submitted = bool(current.get("submitted")) and not is_retry
            if not was_submitted and not current.get("disputed"):
                record_practice_result(self._state, mid, current, is_ok)
                self._record_wrong_book(mid, current, is_ok, user_answer=ans_clean, feedback=feedback)
            if not was_submitted or is_retry:
                current.update(submitted=True, user_answer=ans_clean, _submitted_answer=ans_clean,
                               _submitted_fingerprint=f"{ans_clean}\u241f{user_process.strip()}\u241f", user_process=user_process,
                               submission_mode="text_only",
                               is_correct=is_ok, process_feedback=feedback,
                               verdict="PASS" if is_ok else "NEEDS_WORK",
                               needs_rescan=False, needs_user_confirm=False)
                if comp_evidence:
                    current["competency_evidence"] = comp_evidence
                self._save()
            return copy.deepcopy(current)
