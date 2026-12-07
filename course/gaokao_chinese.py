# -*- coding: utf-8 -*-
"""高考语文原生课程模块：C01–C06 教研模块 + 课内文言文精读（可点击简易注释）+ 练题与过程评估。"""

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


# 依据《普通高中语文课程标准（2017年版2020/2025年修订）》与新高考语文教考衔接命题趋势
GAOKAO_CHINESE_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "C01",
        "name": "信息类文本阅读",
        "scope": "非连续性多文本整合、概念界定、论证结构分析、信息筛选与微项目情境任务",
        "prerequisites": [],
        "teaching_focus": "多文本间互补/递进/辩驳关系建构；警惕偷换概念、强加因果、以偏概全、无中生有；按真实任务身份组织答案",
    },
    {
        "id": "C02",
        "name": "文学类文本阅读",
        "scope": "小说/散文叙事视角、人物心理与留白、意象与结构张力、双文本互证与审美鉴赏",
        "prerequisites": ["C01"],
        "teaching_focus": "反对套话模板（如泛泛而谈“生动形象”），要求紧扣具体文本语境分析叙事效果与双文本对照",
    },
    {
        "id": "C03",
        "name": "文言文阅读与教考衔接",
        "scope": "课内20篇必背文言文迁移、实词虚词推断、断句、文化常识、信息归因与直译",
        "prerequisites": [],
        "teaching_focus": "以课内实词虚词和特殊句式（判断/被动/倒装/省略）为锚点迁移课外；翻译抓“留删补换调”与动词三态",
    },
    {
        "id": "C04",
        "name": "古代诗歌鉴赏",
        "scope": "意象意境、抒情方式与表现手法、炼字炼句、典故情感脉络与双诗比较阅读",
        "prerequisites": ["C03"],
        "teaching_focus": "由景入情、知人论世；关注题目/注释/诗眼线索；避免贴标签式答手法，落回具体情感与语境效果",
    },
    {
        "id": "C05",
        "name": "语言文字运用",
        "scope": "语境成语与词语辨析、病句修改、情境补写、标点与修辞交际效果、图文转化",
        "prerequisites": ["C01"],
        "teaching_focus": "结合上下文逻辑与交际目的分析语言表达效果，强化语篇衔接与精准压缩/仿写",
    },
    {
        "id": "C06",
        "name": "思辨写作与任务驱动",
        "scope": "审题立意、核心概念界定、二元/多元辩证关系、分论点推进、去模板化说理",
        "prerequisites": ["C01", "C02"],
        "teaching_focus": "核心概念先界定再展开；防套作与假大空排比；在具体情境与反面观照中推进思辨层次",
    },
)

CHINESE_MODULE_MAP = {m["id"]: m for m in GAOKAO_CHINESE_MODULES}


# 课内必背文言文精读库（精选新高考高频核心篇目，支持点击词条查看简易注释）
CLASSICAL_TEXTS: tuple[dict[str, Any], ...] = (
    {
        "id": "quanxue",
        "title": "劝学（节选）",
        "author": "荀子",
        "source": "必修上册 · 教考衔接高频",
        "paragraphs": [
            "君子曰：学不可以已。青，取之于蓝，而青于蓝；冰，水为之，而寒于水。木直中绳，𫐓以为轮，其曲中规。虽有槁暴，不复挺者，𫐓使之然也。故木受绳则直，金就砺则利，君子博学而日参省乎己，则知明而行无过矣。",
            "吾尝终日而思矣，不如须臾之所学也；吾尝跂而望矣，不如登高之博见也。登高而招，臂非加长也，而见者远；顺风而呼，声非加疾也，而闻者彰。假舆马者，非利足也，而致千里；假舟楫者，非能水也，而绝江河。君子生非异也，善假于物也。",
        ],
        "notes": {
            "已": "停止。",
            "中绳": "合乎墨线（中，zhòng，合乎）。",
            "𫐓": "同“煣”（róu），用火烘烤木材使之弯曲。",
            "槁暴": "晒干（槁，枯；暴，pù，同“曝”，晒）。",
            "就砺": "靠近磨刀石（就，接近、靠近；砺，磨刀石）。",
            "参省": "检验、反省（参，cān，验、检查；省，xǐng，省察）。",
            "知明": "智慧明达（知，zhì，同“智”）。",
            "须臾": "片刻，一会儿。",
            "跂": "踮起脚后跟（qì）。",
            "疾": "劲疾、强（这里指声音宏大）。",
            "彰": "清楚、明显。",
            "假": "借助、利用。",
            "致": "到达。",
            "绝": "横渡。",
            "生": "同“性”，天性、资质。",
        },
    },
    {
        "id": "shishuo",
        "title": "师说（节选）",
        "author": "韩愈",
        "source": "必修上册 · 教考衔接高频",
        "paragraphs": [
            "古之学者必有师。师者，所以传道受业解惑也。人非生而知之者，孰能无惑？惑而不从师，其为惑也，终不解矣。生乎吾前，其闻道也固先乎吾，吾从而师之；生乎吾后，其闻道也亦先乎吾，吾从而师之。吾师道也，夫庸知其年之先后生于吾乎？是故无贵无贱，无长无少，道之所存，师之所存也。",
            "嗟乎！师道之不传也久矣！欲人之无惑也难矣！古之圣人，其出人也远矣，犹且从师而问焉；今之众人，其下圣人也亦远矣，而耻学于师。是故圣益圣，愚益愚。圣人之所以为圣，愚人之所以为愚，其皆出于此乎？",
        ],
        "notes": {
            "学者": "古今异义：求学的人（今义指在学术上有一定成就的人）。",
            "所以": "古今异义：用来……的（或“……的凭借”）。",
            "受业": "教授学业（受，同“授”）。",
            "固": "本来。",
            "师之": "以之为师（师，名词意动用法）。",
            "庸知": "哪管、岂管（庸，表示反问语气）。",
            "无贵无贱": "无论尊贵还是卑贱（无，无论、不分）。",
            "出人": "超出一般人。",
            "众人": "古今异义：一般人、普通人。",
            "耻学于师": "以向老师学习为耻（耻，形容词意动用法）。",
            "益": "更加、越发。",
            "其皆出于此乎": "大概都出于这个原因吧（其，表揣测语气，大概）。",
        },
    },
    {
        "id": "chibifu",
        "title": "赤壁赋（节选）",
        "author": "苏轼",
        "source": "必修上册 · 教考衔接高频",
        "paragraphs": [
            "苏子曰：“客亦知夫水与月乎？逝者如斯，而未尝往也；盈虚者如彼，而卒莫消长也。盖将自其变者而观之，则天地曾不能以一瞬；自其不变者而观之，则物与我皆无尽也，而又何羡乎！且夫天地之间，物各有主，苟非吾之所有，虽一毫而莫取。惟江上之清风，与山间之明月，耳得之而为声，目遇之而成色，取之无禁，用之不竭，是造物者之无尽藏也，而吾与子之所共适。”",
        ],
        "notes": {
            "逝者如斯": "流去的江水像这样（不断流逝）。",
            "盈虚": "月圆和月缺（盈，满；虚，缺）。",
            "卒": "终究、到底。",
            "消长": "减少和增长（长，zhǎng）。",
            "曾": "竟然、简直（读 zēng，加强否定语气）。",
            "苟": "如果、假如。",
            "虽": "即使。",
            "莫取": "不取（莫，不要、不）。",
            "造物者": "自然界（原指天地万物的主宰）。",
            "无尽藏": "无穷无尽的宝藏（藏，zàng）。",
            "共适": "共同享用（适，享有）。",
        },
    },
    {
        "id": "liuguolun",
        "title": "六国论（节选）",
        "author": "苏洵",
        "source": "必修下册 · 史论思辨高频",
        "paragraphs": [
            "六国破灭，非兵不利，战不善，弊在赂秦。赂秦而力亏，破灭之道也。或曰：六国互丧，率赂秦耶？曰：不赂者以赂者丧。盖失强援，不能独完。故曰：弊在赂秦也。",
            "秦以攻取之外，小则获邑，大则得城。较秦之所得，与战胜而得者，其实百倍；诸侯之所亡，与战败而亡者，其实亦百倍。则秦之所大欲，诸侯之所大患，固不在战矣。",
        ],
        "notes": {
            "兵": "兵器、武器。",
            "弊": "弊病、毛病。",
            "赂秦": "割地贿赂秦国。",
            "力亏": "国力亏损、削弱。",
            "或曰": "有人说（或，有的人）。",
            "互丧": "相继灭亡（互，交互、相继）。",
            "率": "全都、一概。",
            "独完": "独自保全。",
            "其实": "古今异义：那实际情况（其，代词；实，实际）。",
            "亡": "丧失、失去。",
            "固": "本来。",
        },
    },
    {
        "id": "guoqinlun",
        "title": "过秦论（节选）",
        "author": "贾谊",
        "source": "选择性必修中册 · 政论高频",
        "paragraphs": [
            "然秦以区区之地，致万乘之势，序八州而朝同列，百有余年矣；然后以六合为家，崤函为宫；一夫作难而七庙隳，身死人手，为天下笑者，何也？仁义不施而攻守之势异也。",
        ],
        "notes": {
            "区区": "微小、狭小。",
            "致": "达到、取得。",
            "万乘": "兵车万辆，代指天子或大国（乘，shèng）。",
            "序八州": "招致八州并使之依次朝拜（序，名词作动词，安排次序）。",
            "朝同列": "使原来的诸侯同列来朝拜（朝，使动用法）。",
            "六合": "天地四方，指天下。",
            "作难": "起事、发难（指陈胜起义）。",
            "七庙隳": "宗庙毁灭，指国家灭亡（隳，huī，毁坏）。",
            "为天下笑": "被动句：被天下人耻笑。",
        },
    },
)

CLASSICAL_MAP = {t["id"]: t for t in CLASSICAL_TEXTS}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _extract_json(text: str) -> dict | None:
    return extract_json_object(text)


def _local_chinese_index(module_id: str) -> list[dict[str, Any]]:
    mod = CHINESE_MODULE_MAP.get(module_id) or GAOKAO_CHINESE_MODULES[0]
    topics = [t.strip() for t in re.split(r"[、，,与及和/]", mod["scope"]) if t.strip()]
    entries: list[dict[str, Any]] = []
    for idx, topic in enumerate(topics[:4], 1):
        entries.append({
            "id": f"{module_id}-K-{idx:02d}",
            "module_id": module_id,
            "kind": "knowledge",
            "name": f"{topic}核心素养要点与概念界定",
            "prerequisites": [],
        })
    for idx, topic in enumerate(topics[:3], 1):
        entries.append({
            "id": f"{module_id}-T-{idx:02d}",
            "module_id": module_id,
            "kind": "technique",
            "name": f"{topic}情境审题与文本证据落点策略",
            "prerequisites": [f"{module_id}-K-{min(idx, len(topics[:4])):02d}"],
        })
    return entries


_LOCAL_CHINESE_QS: tuple[dict[str, str], ...] = (
    {
        "module_id": "C03",
        "stem": "《师说》中“古之学者必有师”与“师者，所以传道受业解惑也”两句里，“学者”与“所以”均为古今异义词。请写出“学者”在文中的准确意思（不超过6字）。",
        "expected_answer": "求学的人",
        "solution": "“学者”古义为“求学的人”，今义指在学术上有一定成就的人；“所以”古义为“用来……的/……的凭借”，今义表因果连词。",
    },
    {
        "module_id": "C03",
        "stem": "《劝学》中“假舟楫者，非能水也，而绝江河”一句里，“绝”的准确含义是什么（不超过4字）？",
        "expected_answer": "横渡",
        "solution": "“绝”在《劝学》此处意为“横渡”；“假”意为“借助、利用”，“水”为名词作动词“游泳”。",
    },
    {
        "module_id": "C03",
        "stem": "《六国论》中“较秦之所得，与战胜而得者，其实百倍”一句里，“其实”在文中的准确意思是什么（不超过6字）？",
        "expected_answer": "那实际情况",
        "solution": "“其实”是古今异义词，古义为两个词“其（那）+ 实（实际情况）”，切忌按现代汉语副词翻译。",
    },
    {
        "module_id": "C01",
        "stem": "信息类文本阅读中，若选项把原文的“可能引发某种趋势”改写为“必然导致该结果”，这属于哪类经典设错类型（不超过6字）？",
        "expected_answer": "过于绝对",
        "solution": "将或然（可能）偷换为必然（一定/必然），属于典型的“过于绝对 / 混淆或然与必然”设错陷阱。",
    },
)


class GaokaoChineseStore:
    """高考语文持久化存储：C01–C06 索引、课内文言文精读选中态、双轴练题与过程评估。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir)
        self.course_dir = os.path.join(self.data_dir, "course")
        self.path = os.path.join(self.course_dir, "gaokao_chinese_state.json")
        self._lock = threading.RLock()
        self._state = self._load()

    @staticmethod
    def _default_state() -> dict[str, Any]:
        return {
            "version": 1,
            "selected_module": "C03",
            "selected_classical": "quanxue",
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
                sel = str(raw.get("selected_module") or "C03")
                st["selected_module"] = sel if sel in CHINESE_MODULE_MAP else "C03"
                cls = str(raw.get("selected_classical") or "quanxue")
                st["selected_classical"] = cls if cls in CLASSICAL_MAP else "quanxue"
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

    def set_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "C03")
        if mid not in CHINESE_MODULE_MAP:
            mid = "C03"
        with self._lock:
            self._state["selected_module"] = mid
            self._save()
        return self.snapshot()

    def set_classical(self, text_id: str) -> dict[str, Any]:
        tid = str(text_id or "quanxue")
        if tid not in CLASSICAL_MAP:
            tid = "quanxue"
        with self._lock:
            self._state["selected_classical"] = tid
            self._save()
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            sel = self._state["selected_module"]
            cls = self._state["selected_classical"]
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
                "selected_classical": cls,
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": [
                    {"id": m["id"], "name": m["name"], "scope": m["scope"], "prerequisites": m["prerequisites"]}
                    for m in GAOKAO_CHINESE_MODULES
                ],
                "classical_list": [
                    {"id": t["id"], "title": t["title"], "author": t["author"], "source": t["source"]}
                    for t in CLASSICAL_TEXTS
                ],
                "current_classical": copy.deepcopy(CLASSICAL_MAP.get(cls) or CLASSICAL_TEXTS[0]),
                "current_index": copy.deepcopy(cur_idx),
                "current_exercise": copy.deepcopy(self._state["exercises"].get(sel)),
                "exercise_queue": copy.deepcopy((self._state.get("exercise_queue") or {}).get(sel) or []),
                "stats": {
                    "module_attempts": total_cnt,
                    "module_correct": correct_cnt,
                    "total_attempts": len(hist),
                },
            }

    def generate_index(self, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
        mod = CHINESE_MODULE_MAP[mid]
        if not profile:
            raise RuntimeError("未检测到可用的出题模型配置，请先在「模型与上下文」中配置出题模型。")
        sys_p = (
            "你是资深新高考语文教研员。请依据《普通高中语文课程标准（2017年版2020/2025年修订）》与新高考素养立意导向"
            "（情境任务、教考衔接、反机械答题模板、多文本整合与思辨），为指定模块输出 JSON："
            f'{{"entries":[{{"id":"{mid}-K-01","module_id":"{mid}","kind":"knowledge","name":"...","prerequisites":[]}}]}}。'
            "要求：至少包含 4 条 knowledge 和 4 条 technique，聚焦真实语境分析与思维路径，不堆砌万能套话模板。"
        )
        usr_p = f"模块：{mid} {mod['name']}\n范围：{mod['scope']}\n教研焦点：{mod.get('teaching_focus', '')}"
        raw = call_model_text(profile, sys_p, [{"role": "user", "content": usr_p}], json_output=True)
        obj = _extract_json(raw)
        entries: list[dict[str, Any]] = []
        if obj and isinstance(obj.get("entries"), list):
            for i, e in enumerate(obj["entries"][:16], 1):
                if isinstance(e, dict) and str(e.get("name") or "").strip():
                    k = "technique" if e.get("kind") == "technique" else "knowledge"
                    entries.append({
                        "id": str(e.get("id") or f"{mid}-{'T' if k == 'technique' else 'K'}-{i:02d}"),
                        "module_id": mid,
                        "kind": k,
                        "name": str(e["name"]).strip()[:160],
                        "prerequisites": list(e.get("prerequisites") or []),
                    })
        if not entries:
            raise RuntimeError("模型返回内容无法解析为合法的语文索引 JSON，请重试。")

        idx_obj = {"module_id": mid, "version": _now_iso(), "source": "ai", "entries": entries}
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
            mid = module_id if (module_id in CHINESE_MODULE_MAP) else (self._state.get("selected_module") or "C03")
            d, n = update_module_targets(self._state, mid, difficulty=difficulty, novelty=novelty)
            self._state["difficulty_target"] = d
            self._state["novelty_target"] = n
            self._save()
        return self.snapshot()

    def generate_exercise(self, module_id: str, *, profile: dict | None = None, difficulty: int | None = None, novelty: int | None = None, keep_current: bool = False) -> dict[str, Any]:
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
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

        mod = CHINESE_MODULE_MAP[mid]
        sys_p = (
            "你是新高考语文命题专家，坚持“无情境不成题、教考衔接、反模板化”。"
            "请严格输出 JSON："
            '{"stem":"题干（含简短文本材料与明确设问）","expected_answer":"简明核心答案要点","solution":"分点解析（说明文本依据与答题思维路径）"}。'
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
            raise RuntimeError("模型返回内容无法解析为合法语文题目 JSON，请重试。")
        ex = {
            "id": f"cex_{uuid.uuid4().hex[:10]}",
            "module_id": mid,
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
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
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
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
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
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("当前模块没有进行中的题目，请先生成一道题。")
            ex = copy.deepcopy(ex)

        ans_clean = str(answer or "").strip()
        if not ans_clean:
            raise ValueError("请输入答案。")
        exp_clean = str(ex.get("expected_answer") or "").strip()
        is_ok = (ans_clean == exp_clean) or (bool(exp_clean) and exp_clean in ans_clean) or (
            len(ans_clean) >= max(4, len(exp_clean) // 2) and ans_clean in exp_clean
        )
        feedback = ""
        if (process.strip() or len(ans_clean) > 8) and evaluator_profile:
            try:
                sys_p = "你是新高考语文阅卷与过程评估教师。请结合参考答案与学生作答，点评文本依据抓准度、概念界定与表述精准度（200字以内），指出空泛套话。"
                usr_p = f"题干：{ex['stem']}\n参考答案：{exp_clean}\n学生答案：{ans_clean}\n作答思路：{process[:2000]}"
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
        mid = module_id if module_id in CHINESE_MODULE_MAP else "C03"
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
