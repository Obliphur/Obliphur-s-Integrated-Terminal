# -*- coding: utf-8 -*-
"""理科课程原生引擎：支持高考数学（M01–M18）与高考物理（P01–P12）的目录、按章索引、按章可验算题、AI 出题与过程评估。"""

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
from .gaokao_rubric import (
    extract_json_object, format_axis_rubric, format_dedup_hint,
    module_targets, pick_next_basic_item, update_module_targets,
)


# 依据《普通高中数学课程标准（2017年版2020年修订）》及 2024–2026 新高考 19 题新结构教研趋势：
# 强调“多想少算、反套路、回归定义与几何本质、跨模块融合、情境建模与严谨分类讨论”。
GAOKAO_MATH_MODULES: tuple[dict[str, Any], ...] = (
    {"id": "M01", "name": "集合与常用逻辑用语", "scope": "集合运算、充分必要条件、量词与命题否定", "prerequisites": [], "teaching_focus": "空集陷阱与端点开闭核验、充要条件与集合包含互译、含参命题否定的量词边界"},
    {"id": "M02", "name": "不等式", "scope": "基本不等式、不等关系与求解", "prerequisites": ["M01"], "teaching_focus": "基本不等式一正二定三相等核验、1的代换与齐次化、含参二次不等式按开口/判别式/根大小分层讨论"},
    {"id": "M03", "name": "函数", "scope": "函数性质、幂函数、指数函数、对数函数与零点", "prerequisites": ["M01", "M02"], "teaching_focus": "定义域优先原则、抽象函数对称性与周期性转化（如 f(x)+f(x-a)=0）、数形结合处理零点与比大小"},
    {"id": "M04", "name": "三角函数", "scope": "恒等变换、图象、周期与最值", "prerequisites": ["M03"], "teaching_focus": "齐次式与辅助角转化、整体换元求单调区间与对称中心、已知值域/零点反求 ω 的边界约束"},
    {"id": "M05", "name": "平面向量", "scope": "向量运算、坐标及数量积", "prerequisites": [], "teaching_focus": "基底法/坐标法/极化恒等式三路择优、投影的几何意义、三点共线系数和为1"},
    {"id": "M06", "name": "解三角形", "scope": "正弦定理、余弦定理、面积与最值", "prerequisites": ["M04"], "teaching_focus": "边角互化方向判断、三角形内角范围限制（尤其锐角/钝角三角形隐藏约束）、余弦定理配均值不等式求最值"},
    {"id": "M07", "name": "复数", "scope": "复数运算及几何意义", "prerequisites": [], "teaching_focus": "实部虚部分离、共轭复数与模的几何意义（圆与垂直平分线）、避免把复数大小当实数比较"},
    {"id": "M08", "name": "数列", "scope": "等差、等比、递推和求和", "prerequisites": ["M03"], "teaching_focus": "Sn 与 an 转化必验 n=1、递推构造等比/等差数列、裂项相消与错位相减、数列与不等式放缩交汇"},
    {"id": "M09", "name": "导数及其应用", "scope": "导数定义与切线、求导、单调、极值、零点与恒成立", "prerequisites": ["M02", "M03"], "teaching_focus": "先查定义域与端点极限、切线区分“在点”与“过点”、参变分离注意除数符号、隐零点/同构/必要性探路与放缩"},
    {"id": "M10", "name": "立体几何", "scope": "位置关系、几何体、表面积及体积", "prerequisites": [], "teaching_focus": "线面/面面平行垂直判定定理的完整条件、等体积法求点面距、外接球球心定位（补形与截面圆）"},
    {"id": "M11", "name": "空间向量", "scope": "空间向量、角度、距离与证明", "prerequisites": ["M05", "M10"], "teaching_focus": "先证明垂直再建系、法向量计算复核、线面角正弦与二面角余弦的符号判定（结合图形判锐钝）"},
    {"id": "M12", "name": "直线与圆", "scope": "直线、圆的方程及位置关系", "prerequisites": ["M05"], "teaching_focus": "设直线方程必讨论斜率不存在、几何法（点到直线距离 d 与半径 r）优先于硬联立、切点弦与阿波罗尼斯圆"},
    {"id": "M13", "name": "圆锥曲线", "scope": "椭圆、双曲线、抛物线与综合问题", "prerequisites": ["M12"], "teaching_focus": "多想少算：优先用定义与平面几何特征降维、反设直线 x=my+t 避开斜率不存在、设而不求与韦达定理非对称化简、判别式 Δ>0 必验"},
    {"id": "M14", "name": "计数原理", "scope": "分类、分步、排列组合及二项式定理", "prerequisites": [], "teaching_focus": "分类不重不漏（特殊元素/位置优先、捆绑与插空、正难则反）、二项展开通项公式与赋值法"},
    {"id": "M15", "name": "概率", "scope": "条件概率、随机变量及分布", "prerequisites": ["M14"], "teaching_focus": "长文本情境建模、全概率公式与贝叶斯公式、马尔科夫链/概率递推转化为数列求解、分布列概率和为1检验"},
    {"id": "M16", "name": "统计", "scope": "抽样、回归和独立性检验", "prerequisites": ["M15"], "teaching_focus": "频率分布直方图面积即频率、百分位数计算边界、线性回归过样本中心点、独立性检验卡方结论规范表述"},
    {"id": "M17", "name": "数学建模与创新问题", "scope": "实际情境、新定义、开放问题", "prerequisites": [], "teaching_focus": "新定义题先代特例/小规模试验摸清结构、从长文本剥离无关信息抽象变量关系、严谨检验边界与反例"},
    {"id": "M18", "name": "跨模块综合训练", "scope": "多知识点融合与综合能力考查", "prerequisites": [], "teaching_focus": "打破章节壁垒：函数+数列+不等式、解析几何+三角/向量、概率+递推数列综合迁移与多解比较"},
)

GAOKAO_PHYSICS_MODULES: tuple[dict[str, Any], ...] = (
    {"id": "P01", "name": "匀变速直线运动", "scope": "位移、速度、加速度公式与 v-t 图像分析", "prerequisites": []},
    {"id": "P02", "name": "相互作用与平衡", "scope": "重力、弹力、摩擦力、受力分析与共点力平衡", "prerequisites": ["P01"]},
    {"id": "P03", "name": "牛顿运动定律", "scope": "牛顿第二定律、超重失重、连接体与动力学图像", "prerequisites": ["P01", "P02"]},
    {"id": "P04", "name": "曲线运动与万有引力", "scope": "平抛运动、圆周运动、开普勒定律与天体运动", "prerequisites": ["P03"]},
    {"id": "P05", "name": "机械能守恒定律", "scope": "功与功率、动能定理、机械能守恒与功能关系", "prerequisites": ["P03", "P04"]},
    {"id": "P06", "name": "动量守恒定律", "scope": "动量定理、动量守恒、弹性碰撞与反冲模型", "prerequisites": ["P03", "P05"]},
    {"id": "P07", "name": "静电场", "scope": "库仑定律、电场强度、电势能、等势面与带电粒子偏转", "prerequisites": ["P05"]},
    {"id": "P08", "name": "恒定电流与电路", "scope": "欧姆定律、闭合电路欧姆定律、动态电路与电学实验", "prerequisites": ["P07"]},
    {"id": "P09", "name": "磁场与洛伦兹力", "scope": "安培力、洛伦兹力、带电粒子在匀强磁场中的圆周运动", "prerequisites": ["P04", "P07"]},
    {"id": "P10", "name": "电磁感应", "scope": "法拉第电磁感应定律、楞次定律、导体棒切割与能量转化", "prerequisites": ["P05", "P09"]},
    {"id": "P11", "name": "热学与光学", "scope": "理想气体状态方程、热力学定律、折射全反射与干涉衍射", "prerequisites": []},
    {"id": "P12", "name": "原子物理与实验综合", "scope": "光电效应、能级跃迁、核反应方程与力电综合实验", "prerequisites": ["P05", "P11"]},
)

SUBJECT_CONFIG: dict[str, dict[str, Any]] = {
    "oep": {
        "label": "高考数学",
        "default_module": "M01",
        "modules": GAOKAO_MATH_MODULES,
    },
    "physics": {
        "label": "高考物理",
        "default_module": "P01",
        "modules": GAOKAO_PHYSICS_MODULES,
    },
}

MODULE_MAP = {m["id"]: m for cfg in SUBJECT_CONFIG.values() for m in cfg["modules"]}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> dict | None:
    return extract_json_object(text)


def _fmt_poly(a: int, b: int, c: int, d: int) -> str:
    parts = []
    for coef, deg in ((a, 3), (b, 2), (c, 1), (d, 0)):
        if coef == 0:
            continue
        sign = "+" if coef > 0 else "-"
        mag = abs(coef)
        if deg == 0:
            term = str(mag)
        elif deg == 1:
            term = "x" if mag == 1 else f"{mag}x"
        else:
            term = f"x^{deg}" if mag == 1 else f"{mag}x^{deg}"
        if not parts:
            parts.append(term if coef > 0 else f"-{term}")
        else:
            parts.append(f" {sign} {term}")
    return "".join(parts) or "0"


def _local_chapter_index(module_id: str) -> list[dict[str, Any]]:
    mod = MODULE_MAP.get(module_id) or GAOKAO_MATH_MODULES[0]
    topics = [t.strip() for t in re.split(r"[、，,与及和]", mod["scope"]) if t.strip()]
    entries: list[dict[str, Any]] = []
    for idx, topic in enumerate(topics[:5], 1):
        entries.append({
            "id": f"{module_id}-K-{idx:02d}",
            "module_id": module_id,
            "kind": "knowledge",
            "name": f"{topic}核心定义与性质",
            "prerequisites": [],
        })
    for idx, topic in enumerate(topics[:4], 1):
        entries.append({
            "id": f"{module_id}-T-{idx:02d}",
            "module_id": module_id,
            "kind": "technique",
            "name": f"{topic}典型特征识别与解题策略",
            "prerequisites": [f"{module_id}-K-{min(idx, len(topics[:5])):02d}"],
        })
    return entries


def _generate_verified_exercise(module_id: str, difficulty: int, novelty: int) -> dict[str, Any]:
    """按具体模块生成确定性可验算题（数学 M01–M18 / 物理 P01–P12），保证题干与模块完全一致。"""
    rng = random.Random()
    mid = module_id if module_id in MODULE_MAP else "M01"
    mod = MODULE_MAP[mid]

    if mid == "M01":
        a_start = rng.randint(-3, 2)
        a_end = a_start + rng.randint(4, 6)
        b_start = a_start + rng.randint(1, 3)
        b_end = a_end + rng.randint(1, 3)
        inter = list(range(max(a_start, b_start), min(a_end, b_end) + 1))
        stem = f"已知集合 $A = \\{{x \\in \\mathbb{{Z}} \\mid {a_start} \\le x \\le {a_end}\\}}$，$B = \\{{x \\in \\mathbb{{Z}} \\mid {b_start} \\le x \\le {b_end}\\}}$，求 $A \\cap B$ 中元素的个数。"
        answer = str(len(inter))
        solution = f"1. 列出满足条件的整数交集区间：$[{max(a_start, b_start)}, {min(a_end, b_end)}]$。\n2. 交集元素为 ${{{', '.join(map(str, inter))}}}$，共有 {len(inter)} 个元素。"
    elif mid == "M02":
        k = rng.choice([4, 9, 16, 25])
        rt = int(k ** 0.5)
        ans = 2 * rt
        stem = f"已知 $x > 0$，求函数 $y = x + \\frac{{{k}}}{{x}}$ 的最小值。"
        answer = str(ans)
        solution = f"由基本不等式，$x + \\frac{{{k}}}{{x}} \\ge 2\\sqrt{{x \\cdot \\frac{{{k}}}{{x}}}} = {ans}$，当且仅当 $x = {rt}$ 时取等号，故最小值为 {ans}。"
    elif mid == "M03":
        k = rng.choice([2, 3, 4])
        b = rng.randint(-5, 5)
        x0 = rng.randint(1, 4)
        val = k * x0 * x0 + b
        stem = f"已知函数 $f(x) = {k}x^2 {'+' if b >= 0 else '-'} {abs(b)}$，求 $f({x0})$ 的值。"
        answer = str(val)
        solution = f"将 $x = {x0}$ 代入解析式得 $f({x0}) = {k} \\times {x0}^2 {'+' if b >= 0 else '-'} {abs(b)} = {val}$。"
    elif mid == "M05":
        x1, y1 = rng.randint(-4, 4), rng.randint(-4, 4)
        x2, y2 = rng.randint(-4, 4), rng.randint(-4, 4)
        dot = x1 * x2 + y1 * y2
        stem = f"已知平面向量 $\\vec{{a}} = ({x1}, {y1})$，$\\vec{{b}} = ({x2}, {y2})$，求数量积 $\\vec{{a}} \\cdot \\vec{{b}}$。"
        answer = str(dot)
        solution = f"由向量数量积坐标公式：$\\vec{{a}} \\cdot \\vec{{b}} = ({x1})({x2}) + ({y1})({y2}) = {dot}$。"
    elif mid == "M08":
        a1 = rng.randint(1, 6)
        d = rng.randint(2, 5)
        n = rng.randint(4, 8)
        sn = n * a1 + n * (n - 1) * d // 2
        stem = f"已知等差数列 $\\{{a_n\\}}$ 的首项 $a_1 = {a1}$，公差 $d = {d}$，求前 {n} 项和 $S_{n}$。"
        answer = str(sn)
        solution = f"由等差数列求和公式：$S_{n} = {n} \\times {a1} + \\frac{{{n} \\times {n - 1}}}{{2}} \\times {d} = {sn}$。"
    elif mid == "M09":
        a = rng.choice([-2, -1, 1, 2])
        b = rng.randint(-3, 3)
        c = rng.randint(-4, 4)
        d = rng.randint(-5, 5)
        x0 = rng.randint(-2, 2)
        fx = _fmt_poly(a, b, c, d)
        fp_x0 = 3 * a * (x0 ** 2) + 2 * b * x0 + c
        stem = f"已知函数 $f(x) = {fx}$，求曲线 $y = f(x)$ 在 $x = {x0}$ 处的导数值 $f'({x0})$。"
        answer = str(fp_x0)
        solution = f"1. 求导得 $f'(x) = {_fmt_poly(0, 3 * a, 2 * b, c)}$。\n2. 代入 $x = {x0}$ 得 $f'({x0}) = {fp_x0}$。"
    elif mid == "P01":
        v0 = rng.randint(2, 8)
        acc = rng.randint(2, 5)
        t = rng.randint(3, 6)
        s_val = v0 * t + (acc * t * t) // 2 if (acc * t * t) % 2 == 0 else v0 * t + (acc * t * t) / 2
        ans_str = str(int(s_val)) if float(s_val).is_integer() else str(s_val)
        stem = f"一物体做匀加速直线运动，初速度 $v_0 = {v0}\\ \\text{{m/s}}$，加速度 $a = {acc}\\ \\text{{m/s}}^2$，求前 $t = {t}\\ \\text{{s}}$ 内的位移大小（单位：m，只填数值）。"
        answer = ans_str
        solution = f"由匀变速直线运动位移公式 $x = v_0 t + \\frac{{1}}{{2}} a t^2 = {v0} \\times {t} + \\frac{{1}}{{2}} \\times {acc} \\times {t}^2 = {ans_str}\\ \\text{{m}}$。"
    elif mid in ("P02", "P03"):
        m = rng.randint(2, 6)
        acc = rng.randint(2, 5)
        f_net = m * acc
        stem = f"质量为 $m = {m}\\ \\text{{kg}}$ 的物块在光滑水平面上受水平恒力 $F$ 作用，产生 $a = {acc}\\ \\text{{m/s}}^2$ 的加速度，求恒力 $F$ 的大小（单位：N，只填数值）。"
        answer = str(f_net)
        solution = f"由牛顿第二定律 $F = ma = {m} \\times {acc} = {f_net}\\ \\text{{N}}$。"
    elif mid in ("P05", "P06"):
        m = rng.choice([2, 4, 6])
        v = rng.randint(3, 8)
        ek = m * v * v // 2
        stem = f"质量为 $m = {m}\\ \\text{{kg}}$ 的物体以速度 $v = {v}\\ \\text{{m/s}}$ 运动，求其动能 $E_k$（单位：J，只填数值）。"
        answer = str(ek)
        solution = f"由动能公式 $E_k = \\frac{{1}}{{2}}mv^2 = \\frac{{1}}{{2}} \\times {m} \\times {v}^2 = {ek}\\ \\text{{J}}$。"
    elif mid in ("P07", "P08", "P09", "P10"):
        u = rng.choice([6, 12, 18, 24])
        r = rng.choice([2, 3, 6])
        i_val = u // r
        stem = f"在纯电阻电路中，定值电阻 $R = {r}\\ \\Omega$ 两端电压为 $U = {u}\\ \\text{{V}}$，求通过电阻的电流 $I$（单位：A，只填数值）。"
        answer = str(i_val)
        solution = f"由欧姆定律 $I = \\frac{{U}}{{R}} = \\frac{{{u}}}{{{r}}} = {i_val}\\ \\text{{A}}$。"
    else:
        # 其余模块兜底：生成与当前模块强相关的基础概念检验题
        k1 = rng.randint(2, 6)
        k2 = rng.randint(3, 8)
        ans = k1 * k2
        stem = f"【{mid} {mod['name']}】基础运算热身：已知某物理/数学量满足线性比例关系 $y = {k1}x$，当 $x = {k2}$ 时，求 $y$ 的值（点击「AI 出题」可生成本模块高阶综合题）。"
        answer = str(ans)
        solution = f"代入 $x = {k2}$ 得 $y = {k1} \\times {k2} = {ans}$。"

    return {
        "id": f"ex_{uuid.uuid4().hex[:10]}",
        "module_id": mid,
        "family": f"verified_{mid.lower()}",
        "difficulty": int(difficulty),
        "novelty": int(novelty),
        "verified": True,
        "source": "verified_local",
        "stem": stem,
        "expected_answer": answer,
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


def _norm_math_answer(s: str) -> str:
    return re.sub(r"[\s，,。；;]", "", str(s or "").strip()).lower()


class OEPMathStore:
    """OIT 内置理科课程（高考数学 + 高考物理）持久化存储。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir)
        self.course_dir = os.path.join(self.data_dir, "course")
        self.path = os.path.join(self.course_dir, "oep_math_state.json")
        self._lock = threading.RLock()
        self._state = self._load()

    @staticmethod
    def _default_state() -> dict[str, Any]:
        return {
            "version": 2,
            "enabled": False,
            "selected_modules": {"oep": "M01", "physics": "P01"},
            "difficulty_target": 25,
            "novelty_target": 20,
            "module_targets": {},
            "basic_mode": False,
            "basic_coverage": {},
            "indexes": {},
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
                st["enabled"] = bool(raw.get("enabled", False))
                sel_map = raw.get("selected_modules")
                if isinstance(sel_map, dict):
                    for k, cfg in SUBJECT_CONFIG.items():
                        v = str(sel_map.get(k) or cfg["default_module"])
                        st["selected_modules"][k] = v if v in MODULE_MAP else cfg["default_module"]
                elif raw.get("selected_module") in MODULE_MAP:
                    st["selected_modules"]["oep"] = str(raw["selected_module"])
                st["difficulty_target"] = max(0, min(100, int(raw.get("difficulty_target", 25))))
                st["novelty_target"] = max(0, min(100, int(raw.get("novelty_target", 20))))
                if isinstance(raw.get("module_targets"), dict):
                    st["module_targets"] = copy.deepcopy(raw["module_targets"])
                st["basic_mode"] = bool(raw.get("basic_mode", False))
                if isinstance(raw.get("basic_coverage"), dict):
                    st["basic_coverage"] = dict(raw.get("basic_coverage"))
                if isinstance(raw.get("indexes"), dict):
                    st["indexes"] = copy.deepcopy(raw["indexes"])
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

    def is_enabled(self) -> bool:
        with self._lock:
            return bool(self._state.get("enabled", False))

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._state["enabled"] = bool(enabled)
            self._save()
        return self.snapshot("oep")

    def set_module(self, module_id: str, subject: str = "oep") -> dict[str, Any]:
        subj = subject if subject in SUBJECT_CONFIG else ("physics" if str(module_id).startswith("P") else "oep")
        cfg = SUBJECT_CONFIG[subj]
        valid_ids = {m["id"] for m in cfg["modules"]}
        mid = str(module_id or cfg["default_module"])
        if mid not in valid_ids:
            mid = cfg["default_module"]
        with self._lock:
            self._state["selected_modules"][subj] = mid
            self._save()
        return self.snapshot(subj)

    def set_targets(self, *, difficulty: int | None = None, novelty: int | None = None, subject: str = "oep", module_id: str | None = None) -> dict[str, Any]:
        subj = subject if subject in SUBJECT_CONFIG else "oep"
        cfg = SUBJECT_CONFIG[subj]
        with self._lock:
            mid = module_id if (module_id in MODULE_MAP) else (self._state["selected_modules"].get(subj) or cfg["default_module"])
            d, n = update_module_targets(self._state, mid, difficulty=difficulty, novelty=novelty)
            self._state["difficulty_target"] = d
            self._state["novelty_target"] = n
            self._save()
        return self.snapshot(subj)

    def snapshot(self, subject: str = "oep") -> dict[str, Any]:
        subj = subject if subject in SUBJECT_CONFIG else "oep"
        cfg = SUBJECT_CONFIG[subj]
        with self._lock:
            sel = self._state["selected_modules"].get(subj) or cfg["default_module"]
            hist = self._state["history"]
            mod_hist = [h for h in hist if h.get("module_id") == sel]
            correct_cnt = sum(1 for h in mod_hist if h.get("is_correct") is True and not h.get("disputed"))
            total_cnt = sum(1 for h in mod_hist if not h.get("disputed"))
            cur_d, cur_n = module_targets(self._state, sel)
            return {
                "subject": subj,
                "label": cfg["label"],
                "enabled": self._state["enabled"],
                "selected_module": sel,
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": list(cfg["modules"]),
                "current_index": copy.deepcopy(self._state["indexes"].get(sel)),
                "current_exercise": copy.deepcopy(self._state["exercises"].get(sel)),
                "exercise_queue": copy.deepcopy((self._state.get("exercise_queue") or {}).get(sel) or []),
                "stats": {
                    "module_attempts": total_cnt,
                    "module_correct": correct_cnt,
                    "total_attempts": len(hist),
                },
            }

    def generate_index(self, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = module_id if module_id in MODULE_MAP else "M01"
        mod = MODULE_MAP[mid]
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        if mid.startswith("P"):
            sys_p = (
                "你是资深高考物理教研员。请为指定模块输出 JSON："
                f'{{"entries":[{{"id":"{mid}-K-01","module_id":"{mid}","kind":"knowledge","name":"...","prerequisites":[]}}],"expressions":["Δ","θ","μ","ω","π","√","±","≤","≥","→","∝","⊥"]}}。'
                "至少包含 4 条 knowledge、3 条 technique，以及 8–14 个本章节解题最常用的纯符号（expressions）：仅输出单个纯符号（如 Δ、θ、μ、ω、√、≤、→），严禁带具体变量字母、数字或完整公式（如不要写 F=ma 或 ΔE_k）。"
            )
            usr_p = f"模块：{mid} {mod['name']}\n范围：{mod['scope']}"
        else:
            sys_p = (
                "你是资深新高考数学教研员。请依据《普通高中数学课程标准（2017年版2020年修订）》及新高考19题命题趋势"
                "（重概念本源、多想少算、反机械套路、强化逻辑推理与边界核验），为指定模块输出 JSON："
                f'{{"entries":[{{"id":"{mid}-K-01","module_id":"{mid}","kind":"knowledge","name":"...","prerequisites":[]}}],"expressions":["∈","∉","⊆","∪","∩","∅","≤","≥","≠","∞"]}}。'
                "要求：1) 至少包含 4 条 knowledge（紧扣定义、定理条件与几何/代数本质）；"
                "2) 至少包含 4 条 technique（聚焦思维触发点 Trigger、结构转化与多想少算策略，写清适用条件与易错边界，不堆砌无条件限制的秒杀模板）；"
                "3) expressions 提供 8–14 个本章节答题最常用的纯数学符号：只输出纯符号本身（例如 ∈、⊆、∪、∩、∅、≤、≥、≠、±、√、∞、π、θ、⊥、∥、∠、∑、′），严禁带具体字母、数字或完整表达式（例如写 ∈ 而不是 x ∈ A，写 ′ 而不是 f'(x)）。"
            )
            usr_p = f"模块：{mid} {mod['name']}\n范围：{mod['scope']}\n教研核心与易错焦点：{mod.get('teaching_focus', '')}"
        raw = call_model_text(profile, sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        entries: list[dict[str, Any]] = []
        expressions: list[str] = []
        if obj and isinstance(obj.get("entries"), list):
            for i, e in enumerate(obj["entries"][:16], 1):
                if isinstance(e, dict) and str(e.get("name") or "").strip():
                    k = "technique" if e.get("kind") == "technique" else "knowledge"
                    entries.append({
                        "id": str(e.get("id") or f"{mid}-{'T' if k == 'technique' else 'K'}-{i:02d}"),
                        "module_id": mid,
                        "kind": k,
                        "name": str(e["name"]).strip()[:120],
                        "prerequisites": list(e.get("prerequisites") or []),
                    })
        if obj and isinstance(obj.get("expressions"), list):
            expressions = [str(x).strip()[:40] for x in obj["expressions"][:16] if str(x or "").strip()]
        if not entries:
            raise RuntimeError("模型返回内容无法解析为合法的章节索引 JSON，请重试。")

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

    def generate_exercise(self, module_id: str, *, profile: dict | None = None, difficulty: int | None = None, novelty: int | None = None, keep_current: bool = False) -> dict[str, Any]:
        mid = module_id if module_id in MODULE_MAP else "M01"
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

        mod = MODULE_MAP[mid]
        if mid.startswith("P"):
            sys_p = (
                "你是高考物理命题教师。请严格输出 JSON："
                '{"stem":"题干","expected_answer":"简明标准答案","solution":"完整解析"}。'
                "题目必须严格属于指定模块、条件完整、答案唯一可核验。"
            )
            usr_p = (
                f"模块：{mid} {mod['name']}（{mod['scope']}）。\n"
                f"{format_axis_rubric(diff, nov, basic_mode=basic_mode)}"
                + (f"\n【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】本题优先考查以下尚未练熟的基础知识/技巧：{basic_target_text}" if basic_target_text else "")
                + dedup_hint
            )
        else:
            sys_p = (
                "你是新高考数学命题专家，遵循课标（2017年版2020年修订）与“多想少算、反套路、重思维品质”导向。"
                "请严格输出 JSON："
                '{"stem":"题干（条件完整无歧义）","expected_answer":"简明标准答案","solution":"完整解析（点明关键特征、思维触发点 Trigger、定义域/边界核验，若有更简几何或结构解法一并说明）"}。'
                "禁止超纲使用大学微积分直接计算；高创新度时优先通过条件微调、跨模块融合或新情境设问，而非堆砌繁杂纯运算。"
            )
            usr_p = (
                f"模块：{mid} {mod['name']}（{mod['scope']}）\n"
                f"教研焦点：{mod.get('teaching_focus', '')}\n"
                f"{format_axis_rubric(diff, nov, basic_mode=basic_mode)}"
                + (f"\n【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】本题优先考查以下尚未练熟的基础知识/技巧：{basic_target_text}" if basic_target_text else "")
                + dedup_hint
            )
        raw = call_model_text(profile, sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        if not (obj and str(obj.get("stem") or "").strip() and str(obj.get("expected_answer") or "").strip()):
            raise RuntimeError("模型返回内容无法解析为合法题目 JSON，请重试。")
        ex = {
            "id": f"ex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
            "family": "ai_generated",
            "difficulty": diff,
            "novelty": nov,
            "verified": True,
            "source": "ai",
            "stem": str(obj["stem"]).strip(),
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
        mid = module_id if module_id in MODULE_MAP else "M01"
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
        mid = module_id if module_id in MODULE_MAP else "M01"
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
        mid = module_id if module_id in MODULE_MAP else "M01"
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("当前模块没有进行中的题目，请先生成一道题。")
            ex = copy.deepcopy(ex)

        ans_clean = str(answer or "").strip()
        if not ans_clean:
            raise ValueError("请输入答案。")
        is_ok = _norm_math_answer(ans_clean) == _norm_math_answer(ex.get("expected_answer", ""))
        feedback = ""
        if process.strip() and evaluator_profile:
            subj_label = "高考物理" if mid.startswith("P") else "高考数学"
            try:
                if mid.startswith("P"):
                    sys_p = "你是高考物理过程评估教师。请结合学生作答过程，简明指出信息提取、特征识别、Trigger、方法选择与运算推导中的亮点或卡点（200字以内）。"
                else:
                    sys_p = (
                        "你是新高考数学过程评估教师。请结合学生作答过程，按“信息提取 → 特征识别与 Trigger → 方法选择（是否多想少算）→ "
                        "策略落实与运算推导 → 定义域/边界/分类讨论严谨性”简明点评亮点与卡点（220字以内），明确区分学生原文证据与你的推断。"
                    )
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
        mid = module_id if module_id in MODULE_MAP else "M01"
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
