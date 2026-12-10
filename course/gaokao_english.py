# -*- coding: utf-8 -*-
"""高考英语原生课程模块：新高考 E01–E05 五大题型、必背高级句型/语法坑点、真题风格出题与新高考评分细则阅卷。"""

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
from .gaokao_rubric import (
    format_axis_rubric, format_dedup_hint,
    module_targets, pick_next_basic_item, update_module_targets,
)
from .storage import CourseSubjectStore


# 依据《普通高中英语课程标准（2017年版2020年修订）》及新高考全国卷五大核心题型
GAOKAO_ENGLISH_MODULES: tuple[dict[str, Any], ...] = (
    {
        "id": "E01",
        "name": "阅读理解与七选五",
        "scope": "细节定位、推理判断、主旨大意、词义猜测与语篇衔接（七选五代词/逻辑连词/原词复现）",
        "prerequisites": [],
        "teaching_focus": "紧扣新高考「语篇逻辑与同义改写」：警惕原文原词拼凑干扰项，重点训练长难句主干拆解与七选五段首/段中衔接词定位。",
        "must_memorize": [
            "阅读正确项铁律：高频表现为原文核心句的「同义改写 / 上下义概括」；照搬原文生僻词却偷换主语/因果的选项多为干扰项",
            "七选五三步锁定：先看空前空后代词（it/they/such/this）指代对象 → 再看逻辑转折/递进/并列（however/instead/besides） → 最后核对段落小标题结构一致性",
            "高频熟词生义：address（处理/演讲）、course（进程/一道菜）、cover（报道/足以支付/行走）、observe（遵守/庆祝）、subject（使遭受/受……支配）",
        ],
    },
    {
        "id": "E02",
        "name": "完形填空（记叙/夹叙夹议）",
        "scope": "语篇情感线与人物心理转折、动词/形容词/副词精准辨析、上下文复现与固定搭配",
        "prerequisites": ["E01"],
        "teaching_focus": "新高考完形重「通篇情感弧线（困境→转折→顿悟/成长）」而非孤立单句语法，必须先通读首尾段定基调，再跨句找复现线索。",
        "must_memorize": [
            "完形黄金法则：首句不设空，首尾呼应定情感主线；单句选不出时，90% 的线索藏在后文 1–3 句的复现或反义对比里",
            "高频情感转折词：relieved（如释重负）、hesitant（犹豫的）、determined（坚定的）、overwhelmed（不知所措的）、grateful（感激的）",
        ],
    },
    {
        "id": "E03",
        "name": "语法填空（有提示词 + 无提示词）",
        "scope": "谓语动词时态语态主谓一致、非谓语动词（doing/done/to do）、词性转换、定语/名词性/状语从句连词、冠词介词代词",
        "prerequisites": [],
        "teaching_focus": "先判句子有几个谓语动词：无谓语填谓语（看时态/语态/主谓一致），已有谓语填非谓语（看主动/被动/目的）；无提示词优先排查冠/介/连/代。",
        "must_memorize": [
            "有提示词动词决策树：先查句中是否已有谓语且无并列连词 → 有则填非谓语（表目的用 to do，主动进行用 doing，被动完成用 done）→ 无则填谓语（时态+语态+单复数）",
            "无提示词四大高频：定语从句（缺主宾用 which/that/who，缺状语用 where/when/why，介词后只用 which/whom）、名词性从句（不缺成分用 that，缺主宾用 what）、冠词（a/an/the）、固定介词搭配",
        ],
    },
    {
        "id": "E04",
        "name": "应用文写作（15 分 · 80 词左右）",
        "scope": "建议信、邀请信、告知/活动报道、求助信、推荐信、演讲稿与投稿短文",
        "prerequisites": ["E03"],
        "teaching_focus": "新高考应用文去模板化、重「交际得体性与要点全覆盖」：开头直切目的不套话，主体分点展开（2–3 个具体细节），结尾自然得体。",
        "must_memorize": [
            "开头自然切入：Knowing that you are keen on..., I'm writing to share/recommend... / Last Friday witnessed an unforgettable activity themed...",
            "高分衔接替换：Besides → What's more / Equally important；Very important → of great significance / play a vital role in",
            "字数与书写红线：控制在 80–110 词，覆盖全部提示要点，杜绝中式直译（如用 attach great importance to 替代 pay very much attention to）",
        ],
    },
    {
        "id": "E05",
        "name": "读后续写（25 分 · 150 词左右）",
        "scope": "两段给定段首句衔接、人物动作/神态/心理细节描写（Show, don't tell）、主题升华与伏笔回收",
        "prerequisites": ["E02", "E04"],
        "teaching_focus": "紧扣新高考五档评分标准：第一段紧承给定段首句并自然引出第二段段首句；第二段完成矛盾解决、回收前文伏笔并点题升华；多用非谓语/倒装/with 复合结构描写动作与情绪。",
        "must_memorize": [
            "情绪动作化（Show, don't tell）：紧张→My heart pounded wildly, palms sweating；感动→A wave of warmth surged through me, tears blurring my vision",
            "高分句型武器：非谓语作状语（Taking a deep breath, she stepped forward.）、with 复合结构（With his eyes sparkling with excitement, ...）、无灵主语（Silence fell over the room.）",
            "两段衔接铁律：第一段尾句必须为第二段段首句铺好场景/情绪台阶；结尾 1–2 句用简洁感悟点题，切忌生硬喊口号",
        ],
    },
    {
        "id": "E06",
        "name": "概要写作（Summary · 60 词左右）",
        "scope": "段落核心要点定位、删除例证细节、同义改写与句式重构（严禁照抄原句）、逻辑衔接与客观转述",
        "prerequisites": ["E01", "E04"],
        "teaching_focus": "新高考概要写作核心规则：提炼每段 1 个主旨要点（通常 3–4 个要点），全程用自己的话同义改写，字数严格控制在 60 词左右（±20 词内），保持客观中立不加个人主观评价。",
        "must_memorize": [
            "概要写作四不原则：不抄原文原句（连续抄袭会被降档）、不写具体例子/数据细节、不加入个人观点（切忌出现 I think / in my opinion）、不遗漏任何段落主旨",
            "同义改写三板斧：词性转换（verb→noun / adj→adv）、句式重组（主动变被动、定语从句压缩为分词短语）、上下义概括（apples, bananas and pears → fruits）",
            "高频逻辑衔接词：因果（consequently / owing to）、转折（nevertheless / whereas）、并列递进（furthermore / additionally）、措施目的（to address this issue / therefore）",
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


def _verified_local_exercise(module_id: str, difficulty: str) -> dict[str, Any]:
    """当未配置模型或模型不可用时，提供新高考英语标准兜底题。"""
    if module_id == "E03":
        return {
            "stem": (
                "【新高考语法填空专项 · 5 空精练】\n"
                "阅读下面短文，在空白处填入 1 个适当的单词或括号内单词的正确形式：\n\n"
                "Traditional Chinese paper-cutting, (1)________ has a history of over 1,500 years, is widely admired for its delicate designs. "
                "Usually (2)________ (make) of red paper, the artworks are pasted on windows during festivals (3)________ (bring) good luck. "
                "In recent years, young designers (4)________ (combine) this ancient craft with modern fashion, making it far more (5)________ (appeal) to global audiences."
            ),
            "solution": (
                "(1) **which**：非限制性定语从句，先行词为 Traditional Chinese paper-cutting，从句缺主语，不能用 that。\n"
                "(2) **made**：句中已有谓语 is admired，paper-cutting 与 make 为被动关系，用过去分词作状语。\n"
                "(3) **to bring**：不定式作目的状语，意为「为了带来好运」。\n"
                "(4) **have combined**：时间状语 In recent years 提示现在完成时，主语 young designers 为复数。\n"
                "(5) **appealing**：make sth. + adj.，此处用形容词 appealing（有吸引力的）作宾补。"
            ),
            "answer": "1. which; 2. made; 3. to bring; 4. have combined; 5. appealing",
            "difficulty": difficulty,
            "verified": True,
        }
    if module_id == "E05":
        return {
            "stem": (
                "【新高考读后续写 · 150 词左右】\n"
                "阅读下面材料，根据其内容和所给段落开头语续写两段，使之构成一篇完整的短文：\n\n"
                "Mia had practiced her violin solo for months, dreaming of performing at the school autumn concert. "
                "However, ten minutes before going on stage, a string snapped with a sharp sound. Panic froze her in place—her spare strings were left at home. "
                "Noticing her trembling hands, Leo, a quiet freshman who also played the violin backstage, hesitated for a second and walked over.\n\n"
                "**Paragraph 1:**\n"
                "*Without saying much, Leo opened his own violin case and handed Mia his instrument.*\n\n"
                "**Paragraph 2:**\n"
                "*When the final note faded away, thunderous applause filled the hall.*"
            ),
            "solution": (
                "**高分构思与采分点：**\n"
                "- **第一段**：承接 Leo 递琴动作 → 描写 Mia 的惊讶、试音/确认与感激（情绪动作化）→ 深吸一口气走上舞台，音乐流畅响起，自然过渡到第二段「最后一个音符落下」。\n"
                "- **第二段**：掌声响起后的神态与鞠躬 → 下台第一时间把琴还给 Leo 并真诚致谢 → 伏笔回收（从独自逐梦转向彼此成全的温暖友谊）。\n"
                "**参考范文节选：**\n"
                "Without saying much, Leo opened his own violin case and handed Mia his instrument. \"Take mine—it's already tuned,\" he whispered with a reassuring smile. "
                "A wave of warmth surged through Mia. Gripping the violin carefully, she stepped onto the stage, took a deep breath, and drew the bow across the strings. "
                "Soon, the melody flowed effortlessly, carrying away every trace of her nervousness.\n\n"
                "When the final note faded away, thunderous applause filled the hall. Mia bowed deeply, her eyes shining with relief. "
                "Rushing backstage, she returned the violin to Leo with heartfelt gratitude. \"You saved my night,\" she said softly. "
                "That evening, Mia realized the sweetest harmony wasn't just in the music, but in the quiet kindness shared between strangers."
            ),
            "answer": "续写需紧扣两段首句，完成借琴登台→演出成功→致谢升华闭环",
            "difficulty": difficulty,
            "verified": True,
        }
    if module_id == "E06":
        return {
            "stem": (
                "【新高考概要写作 · 60 词左右】\n"
                "阅读下面短文，根据其内容写一篇 60 词左右的内容概要（严禁直接抄袭原文原句，不添加个人评论）：\n\n"
                "Urban vertical farming—growing crops in stacked layers indoors—has gained worldwide attention as cities expand and farmland shrinks. "
                "Unlike traditional agriculture, vertical farms rely on controlled environments where light, temperature, and humidity are precisely regulated.\n\n"
                "This method brings notable environmental advantages. Because water is recycled in closed loops, vertical farms use up to 90 percent less water than open fields. "
                "Moreover, crops are grown close to consumers, drastically cutting transportation emissions and food spoilage.\n\n"
                "However, high energy consumption remains a major obstacle. Artificial LED lighting and climate control systems require substantial electricity, making operational costs far higher than those of conventional farms. "
                "As a result, many vertical farms currently struggle to make a profit unless powered by affordable renewable energy.\n\n"
                "Despite these hurdles, researchers believe technological breakthroughs in solar power and energy-efficient LEDs will gradually lower costs, allowing vertical farming to serve as a vital supplement to traditional agriculture."
            ),
            "solution": (
                "**4 个核心采分要点：**\n"
                "1. 垂直农业在室内可控环境中多层种植，因城市扩张和耕地减少而受关注；\n"
                "2. 环保优势显著：大幅节水，且贴近消费者从而减少运输排放与损耗；\n"
                "3. 主要瓶颈：人工照明和温控耗电量大、运营成本高导致盈利困难；\n"
                "4. 未来前景：随着清洁能源与节能照明进步，有望成为传统农业的重要补充。\n\n"
                "**参考范文（61 词）：**\n"
                "Driven by urbanization and shrinking farmland, indoor vertical farming grows crops under precisely controlled conditions. "
                "It offers remarkable eco-benefits by conserving water and minimizing transport emissions and waste. "
                "Nevertheless, heavy electricity demands for lighting and climate control result in steep costs and profitability challenges. "
                "Still, advances in renewable energy and efficient lighting are expected to make it a valuable complement to conventional farming."
            ),
            "answer": "覆盖定义背景+节水减排优势+高能耗成本瓶颈+技术降本前景，60词左右且同义改写",
            "difficulty": difficulty,
            "verified": True,
        }
    return {
        "stem": (
            f"【新高考英语应用文写作 · {module_id}】\n"
            "假定你是李华，你校英语社将举办主题为「Green Campus, Bright Future」的环保创意展。请你给交换生朋友 Chris 写一封邮件，邀请他参加并投稿一件环保小作品。\n"
            "内容包括：\n"
            "1. 活动时间与地点；\n"
            "2. 展览主要内容与作品要求；\n"
            "3. 期待回复。\n"
            "注意：词数 80 左右，开头和结尾已为你写好，不计入总词数。"
        ),
        "solution": (
            "**采分点：**① 明确写清时间地点与活动主题；② 具体说明展览内容与作品要求（如废旧材料再利用、附简短英文说明）；③ 语气自然得体、句式丰富无中式英语。\n\n"
            "**参考范文：**\n"
            "Dear Chris,\n"
            "Knowing that you are passionate about environmental protection, I'm writing to invite you to our English Club's creative exhibition themed \"Green Campus, Bright Future.\"\n"
            "Scheduled for next Friday afternoon in the school hall, the event will showcase eco-friendly crafts and posters made by students. "
            "We would be thrilled if you could submit a small piece created from recycled materials, along with a brief English introduction explaining your inspiration.\n"
            "I'm sure your creativity will add a special touch to the exhibition. Looking forward to your early reply!\n"
            "Yours,\nLi Hua"
        ),
        "answer": "覆盖时间地点+展览内容与作品要求+得体邀请，80-110词",
        "difficulty": difficulty,
        "verified": True,
    }


class GaokaoEnglishStore(CourseSubjectStore):
    """高考英语原生状态管理与 AI 索引/出题/新高考评分细则阅卷服务。"""

    course_id = "gaokao_english"
    legacy_filename = "gaokao_english_state.json"

    def _default_state(self) -> dict[str, Any]:
        return {
            "active_module_id": "E03",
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
        self._ensure_builtin_memory_cards(base)
        return base

    def _ensure_builtin_memory_cards(self, state: dict[str, Any]) -> None:
        idx_map = state.setdefault("index_items", {})
        for mod in GAOKAO_ENGLISH_MODULES:
            mid = mod["id"]
            items = idx_map.setdefault(mid, [])
            existing_titles = {it.get("title") for it in items if isinstance(it, dict)}
            for i, tip in enumerate(mod.get("must_memorize") or [], 1):
                title = f"必背技巧/高频表达 {i}"
                if title not in existing_titles:
                    items.append({
                        "id": f"emem_{mid}_{i}",
                        "kind": "memory",
                        "title": title,
                        "summary": tip,
                        "pitfall": "新高考英语重语篇逻辑与地道表达，避免机械套模板。",
                        "builtin": True,
                    })

    def get_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "E03").strip().upper()
        for m in GAOKAO_ENGLISH_MODULES:
            if m["id"] == mid:
                return dict(m)
        return dict(GAOKAO_ENGLISH_MODULES[0])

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
            mid = self.get_module(module_id or self._state.get("active_module") or "E03")["id"]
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
            active_id = self._state.get("active_module_id") or "E03"
            mem_set = set(self._state.get("memorized_ids") or [])
            modules = []
            for m in GAOKAO_ENGLISH_MODULES:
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
            }

    def generate_index(self, ai_store: Any, module_id: str, *, profile: dict | None = None) -> dict[str, Any]:
        mod = self.get_module(module_id)
        mid = mod["id"]
        prompt = (
            f"请为新高考英语模块 {mid}《{mod['name']}》（范围：{mod['scope']}）生成结构化考点与高分提分技巧索引。\n"
            f"【教研重点】{mod.get('teaching_focus', '')}\n"
            "仅输出 JSON 数组，每项包含字段：kind（'knowledge' 或 'technique'）、title、summary、pitfall。"
            "生成 4 条高频考点/句式 + 4 条避坑与提分技巧。"
        )
        items: list[dict[str, Any]] = []
        used_model = "local-fallback"
        prof = profile or (ai_store.resolve_role_profile("generator") if hasattr(ai_store, "resolve_role_profile") else None)
        if prof:
            try:
                raw_text = call_model_text(
                    prof,
                    "你是中国新高考英语特级教研员，仅输出合法 JSON 数组。",
                    [{"role": "user", "content": prompt}],
                    json_output=True,
                )
                used_model = str(prof.get("model") or prof.get("label") or "ai")
                parsed = _extract_json(raw_text)
                if isinstance(parsed, list):
                    for idx, it in enumerate(parsed[:12]):
                        if isinstance(it, dict) and it.get("title"):
                            items.append({
                                "id": f"eidx_{mid}_{idx + 1}",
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
                        "id": f"eidx_{mid}_k1",
                        "kind": "knowledge",
                        "title": f"{mod['name']}核心考查维度",
                        "summary": mod["scope"],
                        "pitfall": mod.get("teaching_focus") or "注意语篇上下文逻辑与地道搭配。",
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
        diff_label = "基础模式（紧扣高频基础表达与规则，难度≤35、创新度≤25）" if basic_mode else f"自适应标准（难度 {eff_diff}/100，创新度 {eff_nov}/100）"
        basic_target_id = ""
        if basic_mode:
            with self._lock:
                mod_items = list((self._state.get("index_items") or {}).get(mid) or [])
                cov = dict(self._state.get("basic_coverage") or {})
            basic_target_id, target_text, cov_done, cov_total = pick_next_basic_item(mod_items, cov)
            if target_text:
                focus = (focus + "\n" if focus else "") + (
                    f"【基础模式定向轮转（已覆盖 {cov_done}/{cov_total}）】"
                    f"本题必须优先巩固以下尚未充分练习的基础表达/规则，词汇难度平实：{target_text}"
                )
        prompt = (
            f"请为新高考英语模块 {mid}《{mod['name']}》命制 1 道「{diff_label}」专项题。\n"
            f"【考查范围】{mod['scope']}\n"
            f"【教研重点】{mod.get('teaching_focus', '')}\n"
            f"{format_axis_rubric(eff_diff, eff_nov, basic_mode=basic_mode)}\n"
            + (f"【指定聚焦】{focus}\n" if focus else "")
            + "要求语言地道自然、贴近新高考全国卷真实语料难度。\n"
            "仅输出 JSON 对象，包含字段：stem（完整英文题干/材料与设问）、solution（逐题解析或高分范文与采分点）、answer（精简核对答案）。"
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
            "你是中国新高考英语命题专家，英文语料地道自然、设问严谨。仅输出合法 JSON 对象。",
            [{"role": "user", "content": prompt + dedup_hint}],
            json_output=True,
        )
        used_model = str(prof.get("model") or prof.get("label") or "ai")
        parsed = _extract_json(raw_text)
        if not (isinstance(parsed, dict) and parsed.get("stem") and parsed.get("solution")):
            raise RuntimeError("模型返回内容无法解析为合法的英语题目 JSON，请重试。")
        ans_text = str(parsed.get("answer") or "").strip()
        ex_data = {
            "stem": str(parsed.get("stem")).strip(),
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
            "id": f"gke_ex_{uuid.uuid4().hex[:10]}",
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
            self._save()
            return copy.deepcopy(ex)

    def submit_attempt(self, ai_store: Any, module_id: str, exercise_id: str, user_answer: str, *, profile: dict | None = None) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = list((self._state.get("exercises") or {}).get(mid) or [])
            target = next((e for e in exs if e.get("id") == exercise_id), None)
            if not target:
                raise ValueError(f"未找到英语题目：{exercise_id}")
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
                        "你是新高考英语资深阅卷老师。客观题逐题核对并点明语法/语篇依据；"
                        "写作题（应用文 15 分 / 读后续写 25 分 / 概要写作 25 分·60词左右）按新高考五档标准给预估分；"
                        "概要写作重点核查要点覆盖率、是否照抄原句、字数控制与客观中立性，并给出 2–3 句地道润色示范。"
                        "开头标明 PASS 或 NEEDS_WORK。"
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
            feedback = "已与参考答案完成本地比对，请对照下方解析/范文核对得分点（配置 AI 模型后可启用新高考五档作文批改与地道润色）。"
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
