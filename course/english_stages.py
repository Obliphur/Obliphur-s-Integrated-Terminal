# -*- coding: utf-8 -*-
"""英语素养 Stage 0–4 课程体系：摸底定级 + 听读写双轨 + 内置分级语料库。"""

from __future__ import annotations

import copy
import random


ENG_STAGES: list[dict] = [
    {
        "stage": 0,
        "cefr": "A2 → B1",
        "title": "Stage 0 · 句型骨架与核心搭配",
        "subtitle": "CEFR A2 → B1 · 高频动宾搭配与日常短句",
        "goal": "打牢主谓宾基本骨架，摆脱逐字翻译动词的习惯，能听写并写出清楚准确的日常英文短段。",
        "min_words": 35,
        "exam_id": "0.exam",
    },
    {
        "stage": 1,
        "cefr": "B1 → B2",
        "title": "Stage 1 · 流畅转述与去中式腔",
        "subtitle": "CEFR B1 → B2 · 修正 Chinglish 与复合句衔接",
        "goal": "系统清理常见中式英语（如 there have / very like / big rain），能自然衔接原因、让步与转述。",
        "min_words": 55,
        "exam_id": "1.exam",
    },
    {
        "stage": 2,
        "cefr": "B2",
        "title": "Stage 2 · 语域切换与地道表达",
        "subtitle": "CEFR B2 · 职场 / 日常 / 评论语气自如切换",
        "goal": "掌握正式与非正式语域边界，熟练运用高频短语动词与地道委婉表达，完成真实沟通回复。",
        "min_words": 80,
        "exam_id": "2.exam",
    },
    {
        "stage": 3,
        "cefr": "B2+ → C1",
        "title": "Stage 3 · 精准思辨与细微词义",
        "subtitle": "CEFR B2+ → C1 · 近义词辨析与信息压缩",
        "goal": "精准区分态度词与程度词（如 claim / assert / imply），能凝练概括长材料并写出有层次的观点论证。",
        "min_words": 110,
        "exam_id": "3.exam",
    },
    {
        "stage": 4,
        "cefr": "C1 → C2",
        "title": "Stage 4 · 母语质感与风格改写",
        "subtitle": "CEFR C1 → C2 · 修辞节奏、文体模仿与高阶润色",
        "goal": "驾驭新闻特稿、学术摘要与叙事评论等不同文体，在句式节奏、留白与词锋上接近母语专业写作者。",
        "min_words": 140,
        "exam_id": "4.exam",
    },
]

_STAGE_MIN_WORDS = {s["stage"]: s["min_words"] for s in ENG_STAGES}

ENG_UNITS: list[dict] = [
    # Stage 0
    {"id": "0.1", "stage": 0, "title": "0.1 高频动宾与介词搭配", "focus": "区分 make / do / take / have 的地道分工与基础时间地点介词。", "drill_focus": "高频动词搭配 + 短句听写", "writing_focus": "日常计划与周末安排", "min_words": 35},
    {"id": "0.2", "stage": 0, "title": "0.2 时态一致与主谓骨架", "focus": "区分一般现在、过去与现在完成时，避免句子缺主语或双谓语。", "drill_focus": "时态一致 + 冠词基础", "writing_focus": "简短事件经过叙述", "min_words": 35},
    {"id": "0.3", "stage": 0, "title": "0.3 日常请求与礼貌回应", "focus": "用 Could you / Would you mind / I'd appreciate 替代生硬祈使句。", "drill_focus": "礼貌请求句型 + 听写", "writing_focus": "向同事或朋友发出请求", "min_words": 40},
    {"id": "0.4", "stage": 0, "title": "0.4 因果与转折基础连接", "focus": "避免 because 与 so 连用，用 so / however 理顺两句话关系。", "drill_focus": "基础连词与句子合并", "writing_focus": "说明原因的小短文", "min_words": 40},
    # Stage 1
    {"id": "1.1", "stage": 1, "title": "1.1 清理高频中式表达", "focus": "告别 very like / open the light / big rain / learn knowledge 等直译陷阱。", "drill_focus": "Chinglish 纠偏 + 听写", "writing_focus": "用自然英文分享学习体会", "min_words": 55},
    {"id": "1.2", "stage": 1, "title": "1.2 存在句与形式主语", "focus": "用 there is/are 与 It takes / It is worth 取代 there have 的直译。", "drill_focus": "存在句与 It 句型", "writing_focus": "介绍一个地方或习惯", "min_words": 55},
    {"id": "1.3", "stage": 1, "title": "1.3 段落内转述与同义替换", "focus": "不照抄原句词汇，用动词化或换视角的方式自然复述观点。", "drill_focus": "同义转述 + 连读听写", "writing_focus": "复述并回应一条建议", "min_words": 60},
    {"id": "1.4", "stage": 1, "title": "1.4 让步与条件句的流畅衔接", "focus": "区分 although / despite / unless，写出不啰嗦的条件与让步。", "drill_focus": "让步与条件结构", "writing_focus": "权衡利弊做决定", "min_words": 60},
    # Stage 2
    {"id": "2.1", "stage": 2, "title": "2.1 语域边界：朋友 vs 职场", "focus": "辨别口语随性表达与得体职场书面语的界线，避免一封邮件半文半白。", "drill_focus": "语域识别 + 邮件改写", "writing_focus": "职场改期或委婉拒绝", "min_words": 80},
    {"id": "2.2", "stage": 2, "title": "2.2 高频短语动词实战", "focus": "自然运用 put off / bring up / follow up / figure out 替代单调大词。", "drill_focus": "短语动词辨析 + 听写", "writing_focus": "项目跟进与问题排查", "min_words": 80},
    {"id": "2.3", "stage": 2, "title": "2.3 委婉反对与建设性反馈", "focus": "用 I see your point, though... / One concern is... 表达不同意见。", "drill_focus": "礼貌异议与缓和语", "writing_focus": "对方案提出保留意见", "min_words": 85},
    {"id": "2.4", "stage": 2, "title": "2.4 非限定从句与信息聚焦", "focus": "用分词短语和定语从句把零碎短句整合成主次分明的一段话。", "drill_focus": "从句整合 + 长句听写", "writing_focus": "写一段简明书评或影评", "min_words": 85},
    # Stage 3
    {"id": "3.1", "stage": 3, "title": "3.1 动词精确度与态度梯度", "focus": "区分 suggest / argue / contend / allege / imply 的立场强弱。", "drill_focus": "近义动词梯度 + 听写", "writing_focus": "客观评述争议观点", "min_words": 110},
    {"id": "3.2", "stage": 3, "title": "3.2 长难句剥离与信息压缩", "focus": "快速抓出长句主干并去掉修饰泡沫，用一半篇幅保留全部核心信息。", "drill_focus": "主干提炼 + 凝练改写", "writing_focus": "外刊短评核心摘要", "min_words": 110},
    {"id": "3.3", "stage": 3, "title": "3.3 抽象名词与客观化表达", "focus": "在评论与分析中适度使用名物化与被动视角，避免通篇 I think。", "drill_focus": "客观视角转换 + 听写", "writing_focus": "分析社会或技术现象", "min_words": 115},
    {"id": "3.4", "stage": 3, "title": "3.4 反驳谬误与立论推进", "focus": "拆解偷换概念或以偏概全，用递进和限定词构建严密反驳。", "drill_focus": "逻辑连接与限定表达", "writing_focus": "针对观点的严谨反驳", "min_words": 115},
    # Stage 4
    {"id": "4.1", "stage": 4, "title": "4.1 句式节奏与长短交错", "focus": "控制段落呼吸感：长句铺陈细节，短句定音收束。", "drill_focus": "节奏与倒装强调 + 听写", "writing_focus": "特稿式场景开篇", "min_words": 140},
    {"id": "4.2", "stage": 4, "title": "4.2 隐喻克制与画面动词", "focus": "用精准动词（anchor, erode, distill, unravel）代替堆砌形容词。", "drill_focus": "动词张力与意象选择", "writing_focus": "文化或艺术随笔段落", "min_words": 140},
    {"id": "4.3", "stage": 4, "title": "4.3 文体仿写：社论 vs 学术", "focus": "精准切换观点社论的锋芒与学术摘要的克制。", "drill_focus": "文体微调 + 学术听写", "writing_focus": "同主题双文体改写", "min_words": 145},
    {"id": "4.4", "stage": 4, "title": "4.4 删繁就简与终稿润色", "focus": "识别冗余副词与空洞套话，把一段平庸英文打磨得干净利落。", "drill_focus": "高阶精简与语感微瑕", "writing_focus": "深度长评与自我润色", "min_words": 150},
]

ENG_EXAMS: list[dict] = [
    {"id": "0.exam", "stage": 0, "title": "Stage 0 考核 · 日常表达过关", "focus": "核心搭配、基础时态、日常请求与 45 词清晰短段。", "min_words": 45},
    {"id": "1.exam", "stage": 1, "title": "Stage 1 考核 · 去中式腔验收", "focus": "无高频 Chinglish、句间衔接自然、65 词以上转述与回应。", "min_words": 65},
    {"id": "2.exam", "stage": 2, "title": "Stage 2 考核 · 语域与地道表达", "focus": "得体职场/委婉沟通、短语动词运用与 90 词以上连贯表达。", "min_words": 90},
    {"id": "3.exam", "stage": 3, "title": "Stage 3 考核 · 精准思辨与压缩", "focus": "态度词精准、信息压缩准确与 120 词以上结构化论证。", "min_words": 120},
    {"id": "4.exam", "stage": 4, "title": "Stage 4 考核 · 母语质感综合验收", "focus": "文体自觉、动词凝练、节奏克制与 150 词以上高阶写作。", "min_words": 150},
]

ENG_UNIT_MAP = {u["id"]: u for u in ENG_UNITS}
ENG_EXAM_MAP = {e["id"]: e for e in ENG_EXAMS}


def get_eng_unit_meta(unit_id: str) -> dict:
    uid = str(unit_id or "0.1")
    if uid in ENG_UNIT_MAP:
        return copy.deepcopy(ENG_UNIT_MAP[uid])
    if uid in ENG_EXAM_MAP:
        return copy.deepcopy(ENG_EXAM_MAP[uid])
    return copy.deepcopy(ENG_UNITS[0])


def get_eng_stage_for_unit(unit_id: str) -> int:
    uid = str(unit_id or "0.1")
    if "." in uid:
        head = uid.split(".", 1)[0]
        if head.isdigit():
            return max(0, min(4, int(head)))
    return 0


ENG_STAGE_EXEMPLARS: dict[int, dict] = {
    0: {
        "stage": 0,
        "title": "Stage 0 对照：把「做决定/下大雨」说自然",
        "weak_example": "Yesterday had a big rain, so I did a decision to stay at home and see a book.",
        "strong_example": "It rained heavily yesterday, so I decided to stay home and read a book.",
        "key_shifts": [
            "不说 big rain / do a decision / see a book，改用 rained heavily / made a decision (decided) / read a book。",
            "天气不用 Yesterday had...，直接用 It rained...。",
        ],
    },
    1: {
        "stage": 1,
        "title": "Stage 1 对照：清理直译与因为所以连用",
        "weak_example": "According to my opinion, there have many students very like learning knowledge from videos, because it is convenient, so they save time.",
        "strong_example": "In my view, many students enjoy picking up new skills from videos because they are convenient and save time.",
        "key_shifts": [
            "去掉 According to my opinion / there have / very like / learning knowledge 四个高频直译。",
            "英文里 because 和 so 不能同时出现。",
        ],
    },
    2: {
        "stage": 2,
        "title": "Stage 2 对照：把生硬拒绝改成得体职场回复",
        "weak_example": "I cannot finish the report tomorrow. Your deadline is too short. Please give me two more days.",
        "strong_example": "Thanks for sending this over. Given the extra data checks needed, I won't be able to wrap up the report by tomorrow—would pushing the deadline to Thursday work for you?",
        "key_shifts": [
            "先简短致谢并给客观原因（Given...），再提出可落地的替代方案。",
            "用 wrap up / push the deadline 替代生硬直白的说法。",
        ],
    },
    3: {
        "stage": 3,
        "title": "Stage 3 对照：用精准动词替代空泛 I think",
        "weak_example": "I think the article says remote work is good, and I think companies should let people work from home more because people are happier.",
        "strong_example": "The article contends that remote work boosts retention, though its reliance on self-reported surveys leaves room for doubt about long-term productivity.",
        "key_shifts": [
            "用 contends / leaves room for doubt 区分作者立场与自己的审慎保留。",
            "用具体机制（boosts retention, self-reported surveys）取代笼统的 is good / happier。",
        ],
    },
    4: {
        "stage": 4,
        "title": "Stage 4 对照：删去套话，让动词扛起画面",
        "weak_example": "In modern society, technology has changed our lives very much. It is very important for us to think carefully about how we use our phones every single day.",
        "strong_example": "Constant connectivity rarely announces itself as a trade-off; it simply crowds out boredom—and with it, the quiet hours where original thought used to take root.",
        "key_shifts": [
            "砍掉 In modern society / very important 之类的空泛起手式。",
            "用 crowds out / take root 等克制具体的动词制造节奏与余味。",
        ],
    },
}


def get_eng_stage_exemplar(stage: int) -> dict:
    st = max(0, min(4, int(stage)))
    return copy.deepcopy(ENG_STAGE_EXEMPLARS[st])


# ---------------------------------------------------------------------------
# 摸底测试（10 题，覆盖 Stage 0–4 每阶 2 题）
# ---------------------------------------------------------------------------

PLACEMENT_QUESTIONS: list[dict] = [
    {
        "id": "pl_0_1",
        "stage": 0,
        "kind": "collocation",
        "prompt": "Which sentence sounds natural?",
        "options": [
            "We need to do a final decision before Friday.",
            "We need to make a final decision before Friday.",
            "We need to take a final decision with Friday.",
            "We need to open a final decision before Friday.",
        ],
        "answer": 1,
        "explanation": "「做决定」固定搭配是 make a decision，不用 do。",
    },
    {
        "id": "pl_0_2",
        "stage": 0,
        "kind": "grammar",
        "prompt": "Choose the correct sentence:",
        "options": [
            "Because I missed the bus, so I was late for class.",
            "Although he was tired, but he finished his homework.",
            "Since I missed the bus, I arrived ten minutes late.",
            "Yesterday had a heavy snow in our city.",
        ],
        "answer": 2,
        "explanation": "英文中 since/because 不与 so 连用，although 不与 but 连用。",
    },
    {
        "id": "pl_1_1",
        "stage": 1,
        "kind": "chinglish",
        "prompt": "How do native speakers naturally express「我很喜欢看科幻电影」?",
        "options": [
            "I very like seeing sci-fi movies.",
            "I am really into watching sci-fi movies.",
            "I very love to look sci-fi movies.",
            "Sci-fi movies are very liked by me.",
        ],
        "answer": 1,
        "explanation": "very 不能直接修饰动词 like；be really into / really enjoy 更地道，看电影用 watch。",
    },
    {
        "id": "pl_1_2",
        "stage": 1,
        "kind": "structure",
        "prompt": "Pick the best way to fix: 'There have three cafés near the station.'",
        "options": [
            "There has three cafés near the station.",
            "Near the station has three cafés.",
            "There are three cafés near the station.",
            "It has three cafés near the station.",
        ],
        "answer": 2,
        "explanation": "表达「某处有……」用 there is / there are，复数名词用 there are。",
    },
    {
        "id": "pl_2_1",
        "stage": 2,
        "kind": "register",
        "prompt": "In a polite work email, which line best asks a client to confirm a time?",
        "options": [
            "Tell me if 3 PM is OK for you ASAP.",
            "Could you let me know if 3 PM works for you?",
            "I order you to confirm 3 PM today.",
            "3 PM is good or not? Reply me.",
        ],
        "answer": 1,
        "explanation": "Could you let me know if ... works for you? 是职场邮件里礼貌且自然的确认句式。",
    },
    {
        "id": "pl_2_2",
        "stage": 2,
        "kind": "phrasal",
        "prompt": "The meeting was ____ until next Tuesday because two speakers were ill.",
        "options": [
            "put off",
            "put up",
            "turned down",
            "broken out",
        ],
        "answer": 0,
        "explanation": "put off 表示「推迟、延期」；turn down 是拒绝，put up 是张贴/留宿。",
    },
    {
        "id": "pl_3_1",
        "stage": 3,
        "kind": "nuance",
        "prompt": "The report ____ that the policy failed, though it offers no direct proof.",
        "options": [
            "proves",
            "demonstrates",
            "insinuates",
            "documents",
        ],
        "answer": 2,
        "explanation": "insinuate 指「暗指、含沙射影」，与后半句「没有直接证据」精准呼应。",
    },
    {
        "id": "pl_3_2",
        "stage": 3,
        "kind": "concision",
        "prompt": "Which revision removes wordiness without losing meaning?",
        "options": [
            "Due to the fact that the budget was tight, we cancelled the trip.",
            "Owing to the tight budget, we called off the trip.",
            "Because of the reason that money was not enough, we cancelled it.",
            "In view of the fact of tight budget, the trip was not happened.",
        ],
        "answer": 1,
        "explanation": "Owing to the tight budget 比 Due to the fact that... 紧凑得多，且 called off 比 cancelled 更具书面/口语通用质感。",
    },
    {
        "id": "pl_4_1",
        "stage": 4,
        "kind": "style",
        "prompt": "Which sentence uses inversion accurately for emphasis?",
        "options": [
            "Seldom we have seen such restraint in a debut novel.",
            "Seldom have we seen such restraint in a debut novel.",
            "Seldom did we saw such restraint in a debut novel.",
            "Have seldom we seen such restraint in a debut novel.",
        ],
        "answer": 1,
        "explanation": "否定副词 seldom 置于句首时，主句需部分倒装：Seldom have we seen...。",
    },
    {
        "id": "pl_4_2",
        "stage": 4,
        "kind": "nuance",
        "prompt": "Choose the sharpest revision for: 'Her speech made the crowd's anger go away slowly.'",
        "options": [
            "Her speech slowly made the crowd not angry anymore.",
            "Her measured remarks gradually defused the crowd's anger.",
            "Her speech canceled the anger of the crowd in a slow way.",
            "Her talking let the crowd's anger disappear step by step.",
        ],
        "answer": 1,
        "explanation": "measured remarks（克制有度的话语）与 defused（缓和、化解）精准且富有画面感。",
    },
]


def generate_placement_test() -> dict:
    questions = []
    for q in PLACEMENT_QUESTIONS:
        item = copy.deepcopy(q)
        item.pop("answer", None)
        item.pop("explanation", None)
        questions.append(item)
    return {
        "mode": "placement",
        "title": "英语起始水平摸底测试（10 题 · 约 2 分钟）",
        "subtitle": "覆盖 Stage 0–4，测完自动定位你的起始阶段并解锁对应单元。",
        "questions": questions,
    }


def grade_placement_test(answers: dict) -> dict:
    ans_map = answers if isinstance(answers, dict) else {}
    stage_correct = {s: 0 for s in range(5)}
    stage_total = {s: 0 for s in range(5)}
    details: list[dict] = []
    total_correct = 0

    for q in PLACEMENT_QUESTIONS:
        st = int(q["stage"])
        stage_total[st] += 1
        raw_val = ans_map.get(q["id"])
        try:
            chosen = int(raw_val) if raw_val is not None and str(raw_val).strip() != "" else -1
        except Exception:
            chosen = -1
        is_ok = chosen == int(q["answer"])
        if is_ok:
            stage_correct[st] += 1
            total_correct += 1
        details.append({
            "id": q["id"],
            "stage": st,
            "prompt": q["prompt"],
            "chosen": chosen,
            "expected": int(q["answer"]),
            "correct": is_ok,
            "explanation": q["explanation"],
        })

    # 逐阶判定：连续站稳才晋级，允许单阶偶然失手 1 题，但若某阶 0 分且下一阶也 0 分则止步
    recommended = 0
    for st in range(1, 5):
        prev_ok = stage_correct[st - 1]
        cur_ok = stage_correct[st]
        if prev_ok >= 1 and cur_ok >= 1 and total_correct >= (st * 2):
            recommended = st
        elif prev_ok == 2 and cur_ok == 2:
            recommended = st
        elif cur_ok == 0:
            break

    score = round(total_correct / max(1, len(PLACEMENT_QUESTIONS)) * 100.0, 1)
    stage_meta = ENG_STAGES[recommended]
    summary = (
        f"摸底答对 {total_correct}/{len(PLACEMENT_QUESTIONS)} 题（{score} 分），"
        f"建议从 {stage_meta['title']}（{stage_meta['cefr']}）起步。"
    )
    return {
        "recommended_stage": recommended,
        "cefr": stage_meta["cefr"],
        "score": score,
        "total_correct": total_correct,
        "total_questions": len(PLACEMENT_QUESTIONS),
        "stage_scores": {str(s): stage_correct[s] for s in range(5)},
        "summary": summary,
        "details": details,
    }


# ---------------------------------------------------------------------------
# 轨 A：语感与听写离线题库（每阶 8 道选择题 + 4 道听写）
# ---------------------------------------------------------------------------

ENG_DRILL_BANK: dict[int, dict] = {
    0: {
        "choices": [
            {
                "id": "d0_c1",
                "kind": "collocation",
                "prompt": "It was ____ outside, so we took a taxi instead of walking.",
                "options": ["big rain", "raining heavily", "heavy raining", "much rain"],
                "answer": 1,
                "explanation": "形容雨下得大用 rain heavily 或 heavy rain（名词），不说 big rain。",
                "expression": {"phrase": "rain heavily", "before": "big rain", "after": "rain heavily / heavy rain", "note": "下大雨的地道搭配"},
            },
            {
                "id": "d0_c2",
                "kind": "collocation",
                "prompt": "I usually ____ an hour practicing piano after dinner.",
                "options": ["cost", "take", "spend", "pay"],
                "answer": 2,
                "explanation": "人作主语「花时间做某事」用 spend + 时间 + doing sth。",
                "expression": {"phrase": "spend time doing", "before": "cost time to do", "after": "spend an hour practicing", "note": "人作主语花时间"},
            },
            {
                "id": "d0_c3",
                "kind": "grammar",
                "prompt": "She ____ in Beijing since 2022.",
                "options": ["lives", "lived", "has lived", "is living"],
                "answer": 2,
                "explanation": "since + 过去时间点表示持续到现在，用现在完成时 has lived。",
                "expression": {"phrase": "has lived here since...", "before": "lives here since...", "after": "has lived here since...", "note": "since 搭配现在完成时"},
            },
            {
                "id": "d0_c4",
                "kind": "politeness",
                "prompt": "Which is the most polite way to ask a colleague for help?",
                "options": [
                    "Help me check this file now.",
                    "Could you help me check this file when you have a minute?",
                    "You check this file for me.",
                    "Why don't you check this file?",
                ],
                "answer": 1,
                "explanation": "Could you ... when you have a minute? 礼貌且留有余地。",
                "expression": {"phrase": "when you have a minute", "before": "Help me now", "after": "Could you... when you have a minute?", "note": "礼貌请求缓冲语"},
            },
            {
                "id": "d0_c5",
                "kind": "collocation",
                "prompt": "Don't forget to ____ the lights before you leave the office.",
                "options": ["close", "turn off", "shut", "stop"],
                "answer": 1,
                "explanation": "开关电器和灯用 turn on / turn off，不用 open / close。",
                "expression": {"phrase": "turn on / turn off the lights", "before": "open/close the lights", "after": "turn on/off the lights", "note": "开关电器固定搭配"},
            },
            {
                "id": "d0_c6",
                "kind": "grammar",
                "prompt": "Choose the natural sentence:",
                "options": [
                    "I look forward to hear from you.",
                    "I look forward to hearing from you.",
                    "I look forward hear from you.",
                    "I am looking forward hear you.",
                ],
                "answer": 1,
                "explanation": "look forward to 里的 to 是介词，后面接动名词 hearing。",
                "expression": {"phrase": "look forward to doing", "before": "look forward to hear", "after": "look forward to hearing from you", "note": "to 作介词后接 -ing"},
            },
            {
                "id": "d0_c7",
                "kind": "collocation",
                "prompt": "We ____ a lot of photos during our trip to Kyoto.",
                "options": ["made", "did", "took", "caught"],
                "answer": 2,
                "explanation": "「拍照」固定搭配是 take photos / take a picture。",
                "expression": {"phrase": "take photos", "before": "make/do photos", "after": "take a lot of photos", "note": "拍照固定动宾搭配"},
            },
            {
                "id": "d0_c8",
                "kind": "grammar",
                "prompt": "Pick the correct sentence:",
                "options": [
                    "He didn't went to the meeting.",
                    "He didn't go to the meeting.",
                    "He no went to the meeting.",
                    "He wasn't go to the meeting.",
                ],
                "answer": 1,
                "explanation": "助动词 didn't 后面动词必须用原形 go。",
                "expression": {"phrase": "didn't + 原形", "before": "didn't went", "after": "didn't go", "note": "一般过去时否定用原形"},
            },
            {
                "id": "d0_c9",
                "kind": "collocation",
                "prompt": "We need to ____ a clear decision before Friday afternoon.",
                "options": ["do", "make", "open", "say"],
                "answer": 1,
                "explanation": "「做决定」固定搭配是 make a decision。",
                "expression": {"phrase": "make a decision", "before": "do a decision", "after": "make a decision", "note": "决定用 make"},
            },
            {
                "id": "d0_c10",
                "kind": "preposition",
                "prompt": "Our study group meets ____ Tuesday ____ 6:30 ____ Room 204.",
                "options": ["in / on / at", "on / at / in", "at / in / on", "on / in / at"],
                "answer": 1,
                "explanation": "星期几用 on，具体钟点用 at，房间内部用 in。",
                "expression": {"phrase": "on + day / at + time / in + room", "before": "in Tuesday at Room 204", "after": "on Tuesday at 6:30 in Room 204", "note": "时间空间介词三维规则"},
            },
            {
                "id": "d0_c11",
                "kind": "article",
                "prompt": "I bought ____ umbrella yesterday, and ____ umbrella broke in the wind.",
                "options": ["a / the", "an / the", "the / a", "an / a"],
                "answer": 1,
                "explanation": "umbrella 以元音音素开头首次提及用 an，再次提及特指用 the。",
                "expression": {"phrase": "an (首次泛指) → the (再次特指)", "before": "a umbrella", "after": "an umbrella ... the umbrella", "note": "冠词首提/复指规则"},
            },
            {
                "id": "d0_c12",
                "kind": "article",
                "prompt": "Thanks for giving me so much useful ____.",
                "options": ["advices", "an advice", "advice", "advice items"],
                "answer": 2,
                "explanation": "advice 是不可数名词，不能加 s 或直接用 an 修饰；可用 a piece of advice。",
                "expression": {"phrase": "useful advice", "before": "useful advices", "after": "useful advice / a piece of advice", "note": "高频不可数名词"},
            },
            {
                "id": "d0_c13",
                "kind": "grammar",
                "prompt": "Please be quiet—the baby ____ right now.",
                "options": ["sleeps", "is sleeping", "slept", "has slept"],
                "answer": 1,
                "explanation": "right now 表示此刻正在进行的动作，用现在进行时 is sleeping。",
                "expression": {"phrase": "be + V-ing (此刻进行)", "before": "sleeps right now", "after": "is sleeping right now", "note": "一般现在 vs 现在进行"},
            },
            {
                "id": "d0_c14",
                "kind": "grammar",
                "prompt": "Which sentence sounds natural?",
                "options": [
                    "I am knowing the answer already.",
                    "I know the answer already.",
                    "I knowing the answer already.",
                    "I am know the answer already.",
                ],
                "answer": 1,
                "explanation": "know 属于状态动词，一般不用于进行时。",
                "expression": {"phrase": "stative verb (know)", "before": "I am knowing", "after": "I know", "note": "状态动词不用进行时"},
            },
            {
                "id": "d0_c15",
                "kind": "grammar",
                "prompt": "Choose the sentence without a comma splice or missing subject:",
                "options": [
                    "Yesterday had heavy snow, schools closed.",
                    "It snowed heavily yesterday, so schools closed.",
                    "Snowed heavily yesterday so closed schools.",
                    "Because it snowed heavily, so schools closed.",
                ],
                "answer": 1,
                "explanation": "天气用形式主语 It，因果结构只用 so 或 because 之一。",
                "expression": {"phrase": "It snowed..., so...", "before": "Yesterday had snow", "after": "It snowed heavily yesterday, so...", "note": "完整主谓与连词"},
            },
            {
                "id": "d0_c16",
                "kind": "connector",
                "prompt": "____ the café was crowded, we found a quiet corner seat.",
                "options": ["Although", "Because", "So", "However"],
                "answer": 0,
                "explanation": "Although 引导让步状语从句，且后半句不再加 but。",
                "expression": {"phrase": "Although ..., ...", "before": "Although ..., but ...", "after": "Although the café was crowded, we found...", "note": "让步不用 but 双连"},
            },
            {
                "id": "d0_c17",
                "kind": "collocation",
                "prompt": "Could you ____ me a favor and hold the door for a second?",
                "options": ["make", "do", "give", "take"],
                "answer": 1,
                "explanation": "「帮个忙」固定搭配是 do someone a favor。",
                "expression": {"phrase": "do sb a favor", "before": "make me a favor", "after": "do me a favor", "note": "favor 搭配 do"},
            },
            {
                "id": "d0_c18",
                "kind": "preposition",
                "prompt": "Please send the updated slides ____ Friday noon at the latest.",
                "options": ["until", "during", "by", "since"],
                "answer": 2,
                "explanation": "by + 时间点表示「不迟于某个截止时间」。",
                "expression": {"phrase": "by + deadline", "before": "until Friday (deadline)", "after": "by Friday noon", "note": "截止时间用 by"},
            },
            {
                "id": "d0_c19",
                "kind": "grammar",
                "prompt": "I ____ to Kyoto twice, and I first ____ there in 2021.",
                "options": ["went / have been", "have been / went", "go / went", "have gone / go"],
                "answer": 1,
                "explanation": "表示累计经验用 have been，后面有明确过去年份 in 2021 用一般过去时 went。",
                "expression": {"phrase": "have been ... / went in 2021", "before": "have been in 2021", "after": "have been twice; first went in 2021", "note": "经验与具体过去区分"},
            },
            {
                "id": "d0_c20",
                "kind": "politeness",
                "prompt": "You can't lend your charger right now. Which reply is natural and helpful?",
                "options": [
                    "No. Buy your own.",
                    "I need it for a call right now, but you can borrow it afterward.",
                    "Sorry sorry sorry maybe impossible forever.",
                    "Do not ask me for a charger.",
                ],
                "answer": 1,
                "explanation": "礼貌拒绝先给简短真实原因，再给可执行替代时间。",
                "expression": {"phrase": "give reason + alternative", "before": "No, can't", "after": "I need it now, but you can borrow it afterward.", "note": "自然婉拒结构"},
            },
            {
                "id": "d0_c21",
                "kind": "modal",
                "prompt": "Entry is free tomorrow, so you ____ buy a ticket.",
                "options": ["mustn't", "don't have to", "couldn't", "shouldn't"],
                "answer": 1,
                "explanation": "don't have to 表示「不必、没有义务」；mustn't 表示「禁止」。",
                "expression": {"phrase": "don't have to vs mustn't", "before": "mustn't buy (meaning no need)", "after": "don't have to buy", "note": "不必 vs 禁止"},
            },
            {
                "id": "d0_c22",
                "kind": "future",
                "prompt": "Wait, I didn't realize it's raining! I ____ grab my umbrella.",
                "options": ["am going to", "will", "grabbed", "have grabbed"],
                "answer": 1,
                "explanation": "说话当下临时做出的决定常用 will。",
                "expression": {"phrase": "will (instant decision)", "before": "am going to (unplanned reaction)", "after": "I'll grab my umbrella.", "note": "临时决定用 will"},
            },
            {
                "id": "d0_c23",
                "kind": "article",
                "prompt": "We had ____ great dinner, and then listened to ____ music.",
                "options": ["a / the", "a / —", "— / a", "the / a"],
                "answer": 1,
                "explanation": "dinner 前有形容词修饰常用 a；泛指音乐（不可数）用零冠词。",
                "expression": {"phrase": "a great dinner / listen to music", "before": "listen to the music (general)", "after": "listen to music", "note": "泛指不可数零冠词"},
            },
            {
                "id": "d0_c24",
                "kind": "connector",
                "prompt": "I left home early. ____, heavy traffic delayed my bus.",
                "options": ["So", "Because", "However", "Although"],
                "answer": 2,
                "explanation": "独立新句开头表示转折用 However，后接逗号。",
                "expression": {"phrase": "However, ...", "before": "Because, heavy traffic...", "after": "However, heavy traffic delayed my bus.", "note": "句首转折副词"},
            },
        ],
        "dictations": [
            {"id": "d0_t1", "sentence": "Could you send me the schedule before five?", "hint_zh": "你能五点前把日程发给我吗？", "focus_words": ["schedule", "before"], "expression": {"phrase": "send me the schedule", "note": "日常请托确认时间"}},
            {"id": "d0_t2", "sentence": "It rained heavily, so we stayed home and cooked.", "hint_zh": "雨下得很大，所以我们待在家里做饭。", "focus_words": ["heavily", "stayed"], "expression": {"phrase": "rained heavily", "note": "下大雨自然表达"}},
            {"id": "d0_t3", "sentence": "I spend thirty minutes reading every night.", "hint_zh": "我每晚花三十分钟阅读。", "focus_words": ["thirty", "reading"], "expression": {"phrase": "spend ... reading", "note": "spend + 时间 + doing"}},
            {"id": "d0_t4", "sentence": "Please turn off the lights when you leave.", "hint_zh": "离开时请把灯关掉。", "focus_words": ["lights", "leave"], "expression": {"phrase": "turn off the lights", "note": "关灯搭配"}},
            {"id": "d0_t5", "sentence": "We are meeting on Friday morning in Room three.", "hint_zh": "我们周五早上在三号教室碰面。", "focus_words": ["Friday", "Room"], "expression": {"phrase": "on Friday / in Room 3", "note": "时间地点介词搭配"}},
            {"id": "d0_t6", "sentence": "She gave me useful advice about the trip.", "hint_zh": "她给了我关于这次旅行很有用的建议。", "focus_words": ["useful", "advice"], "expression": {"phrase": "useful advice", "note": "advice 不可数"}},
            {"id": "d0_t7", "sentence": "I haven't finished reading the article yet.", "hint_zh": "我还没读完那篇文章。", "focus_words": ["haven't", "yet"], "expression": {"phrase": "haven't done ... yet", "note": "现在完成时否定与缩略"}},
            {"id": "d0_t8", "sentence": "Would you mind lowering the volume a little?", "hint_zh": "你介意把音量稍微调低一点吗？", "focus_words": ["mind", "volume"], "expression": {"phrase": "Would you mind + -ing", "note": "礼貌委婉请求"}},
            {"id": "d0_t9", "sentence": "Although I was tired, I finished the draft on time.", "hint_zh": "虽然我很累，但还是按时完成了初稿。", "focus_words": ["Although", "draft"], "expression": {"phrase": "Although ..., ...", "note": "让步句型"}},
            {"id": "d0_t10", "sentence": "I'll call you back as soon as I get home.", "hint_zh": "我一到家就给你回电话。", "focus_words": ["call", "soon"], "expression": {"phrase": "as soon as", "note": "临时承诺与时间从句"}},
            {"id": "d0_t11", "sentence": "You don't have to bring anything to the dinner.", "hint_zh": "你不必带任何东西来参加晚餐。", "focus_words": ["have", "anything"], "expression": {"phrase": "don't have to", "note": "表达不必"}},
            {"id": "d0_t12", "sentence": "He decided to take a short walk after lunch.", "hint_zh": "他决定午饭后去短途散步。", "focus_words": ["decided", "walk"], "expression": {"phrase": "take a walk", "note": "散步搭配"}},
        ],
    },
    1: {
        "choices": [
            {
                "id": "d1_c1",
                "kind": "chinglish",
                "prompt": "Replace the Chinglish: 'I want to learn more knowledge about astronomy.'",
                "options": [
                    "I want to study more knowledge of astronomy.",
                    "I want to learn more about astronomy.",
                    "I want to know more knowledges in astronomy.",
                    "I want to take knowledge on astronomy.",
                ],
                "answer": 1,
                "explanation": "knowledge 不可数且一般不与 learn 搭配，直接说 learn more about... 最自然。",
                "expression": {"phrase": "learn more about", "before": "learn more knowledge about", "after": "learn more about astronomy", "note": "去掉多余的 knowledge"},
            },
            {
                "id": "d1_c2",
                "kind": "chinglish",
                "prompt": "Which sentence avoids Chinglish?",
                "options": [
                    "The price of this laptop is very expensive.",
                    "This laptop is quite pricey, though the screen is great.",
                    "This laptop's price is very cheap.",
                    "The price is high expensive.",
                ],
                "answer": 1,
                "explanation": "price 只能说 high / low，东西本身才说 expensive / pricey / cheap。",
                "expression": {"phrase": "the price is high / sth is pricey", "before": "the price is expensive", "after": "the price is high / it's pricey", "note": "价格高低用 high/low"},
            },
            {
                "id": "d1_c3",
                "kind": "grammar",
                "prompt": "____ the bad weather, the outdoor concert went ahead as planned.",
                "options": ["Although", "Even though", "Despite", "Because"],
                "answer": 2,
                "explanation": "Despite 后接名词短语（the bad weather），Although 后接完整从句。",
                "expression": {"phrase": "Despite + 名词短语", "before": "Despite it rained", "after": "Despite the bad weather", "note": "despite 后不接完整句子"},
            },
            {
                "id": "d1_c4",
                "kind": "chinglish",
                "prompt": "Fix: 'She married with a musician last year.'",
                "options": [
                    "She got married with a musician last year.",
                    "She married to a musician last year.",
                    "She married a musician last year.",
                    "She married together with a musician last year.",
                ],
                "answer": 2,
                "explanation": "marry 作及物动词直接接人（marry someone），或用 be/get married to someone。",
                "expression": {"phrase": "marry sb / get married to sb", "before": "marry with sb", "after": "marry sb / get married to sb", "note": "结婚介词陷阱"},
            },
            {
                "id": "d1_c5",
                "kind": "chinglish",
                "prompt": "Fix: 'I very appreciate your timely help.'",
                "options": [
                    "I much appreciate your timely help.",
                    "I really appreciate your timely help.",
                    "I am very appreciate your timely help.",
                    "I appreciate very much of your help.",
                ],
                "answer": 1,
                "explanation": "very 不能直接修饰动词 appreciate；用 really appreciate 或 greatly appreciate。",
                "expression": {"phrase": "really / greatly appreciate", "before": "very appreciate", "after": "really appreciate your help", "note": "修饰动词用 really/greatly"},
            },
            {
                "id": "d1_c6",
                "kind": "structure",
                "prompt": "Choose the most natural way to say「学好英文需要时间」:",
                "options": [
                    "Learn English well needs time.",
                    "It takes time to build real fluency in English.",
                    "To study English good requires many times.",
                    "English well needs spending time.",
                ],
                "answer": 1,
                "explanation": "用形式主语 It takes time to... 比动名词硬起头更顺畅。",
                "expression": {"phrase": "It takes time to...", "before": "Do sth well needs time", "after": "It takes time to build fluency", "note": "形式主语表达耗时"},
            },
            {
                "id": "d1_c7",
                "kind": "chinglish",
                "prompt": "Fix: 'Let's discuss about the next step.'",
                "options": [
                    "Let's discuss on the next step.",
                    "Let's discuss the next step.",
                    "Let's talk the next step.",
                    "Let's discuss with the next step.",
                ],
                "answer": 1,
                "explanation": "discuss 是及物动词，直接接宾语，不加 about。",
                "expression": {"phrase": "discuss sth", "before": "discuss about sth", "after": "discuss the next step", "note": "discuss 直接接宾语"},
            },
            {
                "id": "d1_c8",
                "kind": "paraphrase",
                "prompt": "Which sentence paraphrases 'The app is hard for beginners to use' naturally?",
                "options": [
                    "The app has a steep learning curve for newcomers.",
                    "Beginners feel the app is difficulty.",
                    "The app is not easy to be used by beginners.",
                    "For beginners, the app makes hard.",
                ],
                "answer": 0,
                "explanation": "have a steep learning curve 是表达「上手门槛高」的地道说法。",
                "expression": {"phrase": "a steep learning curve", "before": "hard for beginners to use", "after": "have a steep learning curve", "note": "上手难地道表达"},
            },
        ],
        "dictations": [
            {"id": "d1_t1", "sentence": "Despite the tight schedule, we managed to finish on time.", "hint_zh": "尽管日程很紧，我们还是设法按时完成了。", "focus_words": ["Despite", "managed"], "expression": {"phrase": "managed to finish on time", "note": "设法完成"}},
            {"id": "d1_t2", "sentence": "It takes patience to break old habits.", "hint_zh": "改掉旧习惯需要耐心。", "focus_words": ["patience", "habits"], "expression": {"phrase": "break old habits", "note": "改掉旧习惯"}},
            {"id": "d1_t3", "sentence": "I really appreciate how clearly you explained that.", "hint_zh": "非常感谢你把那件事解释得这么清楚。", "focus_words": ["appreciate", "clearly"], "expression": {"phrase": "really appreciate", "note": "真诚致谢"}},
            {"id": "d1_t4", "sentence": "There are plenty of quiet cafés near the library.", "hint_zh": "图书馆附近有很多安静的咖啡馆。", "focus_words": ["plenty", "library"], "expression": {"phrase": "plenty of", "note": "充足的、许多"}},
        ],
    },
    2: {
        "choices": [
            {
                "id": "d2_c1",
                "kind": "register",
                "prompt": "You need to decline a meeting politely in an email. Which sounds best?",
                "options": [
                    "No, I don't want to join your meeting.",
                    "I'm afraid I won't be able to make it, as I have a prior commitment.",
                    "I reject your invitation because I'm busy.",
                    "Sorry, I can't go. Maybe next time lol.",
                ],
                "answer": 1,
                "explanation": "I'm afraid I won't be able to make it + prior commitment 是地道得体的职场婉拒。",
                "expression": {"phrase": "have a prior commitment", "before": "I am busy so I reject", "after": "I won't be able to make it due to a prior commitment", "note": "得体婉拒理由"},
            },
            {
                "id": "d2_c2",
                "kind": "phrasal",
                "prompt": "We haven't ____ why the build keeps failing on Windows.",
                "options": ["figured out", "made up", "given away", "looked up"],
                "answer": 0,
                "explanation": "figure out 表示「弄明白、查清原因」。",
                "expression": {"phrase": "figure out", "before": "find the reason of", "after": "figure out why...", "note": "排查弄清原因"},
            },
            {
                "id": "d2_c3",
                "kind": "register",
                "prompt": "Which opener is appropriate for following up on an unanswered email?",
                "options": [
                    "Why didn't you reply to me?",
                    "Just checking in to see if you had a chance to look at my earlier note.",
                    "Answer my email right now please.",
                    "I sent you an email last week, did you forget?",
                ],
                "answer": 1,
                "explanation": "Just checking in to see if you had a chance to... 温和不压迫，职场极常用。",
                "expression": {"phrase": "Just checking in to see if...", "before": "Why didn't you reply?", "after": "Just checking in to see if you had a chance to...", "note": "礼貌跟进邮件开场"},
            },
            {
                "id": "d2_c4",
                "kind": "phrasal",
                "prompt": "During the review, she ____ a concern that nobody had noticed.",
                "options": ["brought up", "called off", "took over", "ran into"],
                "answer": 0,
                "explanation": "bring up 表示在讨论中「提出（话题、顾虑）」。",
                "expression": {"phrase": "bring up a concern", "before": "say a worry", "after": "bring up a concern", "note": "在会议中提出顾虑"},
            },
            {
                "id": "d2_c5",
                "kind": "nuance",
                "prompt": "Pick the best way to disagree constructively:",
                "options": [
                    "Your plan makes zero sense.",
                    "I see where you're coming from, though I worry the timeline is too tight.",
                    "I totally disagree with your wrong idea.",
                    "You didn't think about the timeline at all.",
                ],
                "answer": 1,
                "explanation": "I see where you're coming from, though... 先承认对方出发点，再切入具体担忧。",
                "expression": {"phrase": "I see where you're coming from, though...", "before": "I disagree with you", "after": "I see where you're coming from, though...", "note": "建设性反驳框架"},
            },
            {
                "id": "d2_c6",
                "kind": "collocation",
                "prompt": "Let's ____ the key points before we wrap up the call.",
                "options": ["recap", "say again", "repeat back", "retell"],
                "answer": 0,
                "explanation": "recap 表示「简要回顾要点」，简洁专业。",
                "expression": {"phrase": "recap the key points", "before": "say the main things again", "after": "recap the key points before wrapping up", "note": "会议收尾复盘"},
            },
            {
                "id": "d2_c7",
                "kind": "grammar",
                "prompt": "Which sentence combines two ideas most smoothly?",
                "options": [
                    "The book was written in 1920, it still feels fresh today.",
                    "Written in 1920, the book still feels remarkably fresh today.",
                    "Writing in 1920, the book still feels fresh today.",
                    "Because written in 1920, so the book feels fresh.",
                ],
                "answer": 1,
                "explanation": "过去分词短语 Written in 1920 作状语，与主语 the book 构成被动关系，避免逗号粘连。",
                "expression": {"phrase": "Written in..., the book...", "before": "It was written in..., it...", "after": "Written in 1920, the book still feels fresh", "note": "分词短语避免逗号粘连"},
            },
            {
                "id": "d2_c8",
                "kind": "register",
                "prompt": "In casual chat with a friend, which sounds most natural?",
                "options": [
                    "I am experiencing extreme fatigue today.",
                    "I'm wiped out today—barely slept last night.",
                    "My energy level has been severely depleted.",
                    "I request permission to rest now.",
                ],
                "answer": 1,
                "explanation": "和朋友聊天用 wiped out 比 experiencing extreme fatigue 自然得多。",
                "expression": {"phrase": "be wiped out", "before": "feel extreme fatigue (in casual chat)", "after": "I'm wiped out today", "note": "日常口语累瘫了"},
            },
        ],
        "dictations": [
            {"id": "d2_t1", "sentence": "I see where you're coming from, though we should test it first.", "hint_zh": "我理解你的出发点，不过我们应该先测试一下。", "focus_words": ["coming", "though"], "expression": {"phrase": "I see where you're coming from", "note": "表示理解对方立场"}},
            {"id": "d2_t2", "sentence": "Let's wrap up early and follow up by email tomorrow.", "hint_zh": "我们早点收尾，明天邮件跟进。", "focus_words": ["wrap", "follow"], "expression": {"phrase": "wrap up / follow up", "note": "收尾与跟进"}},
            {"id": "d2_t3", "sentence": "She brought up a valid point about the budget limit.", "hint_zh": "她就预算上限提出了一个很中肯的观点。", "focus_words": ["brought", "valid"], "expression": {"phrase": "a valid point", "note": "中肯的观点"}},
            {"id": "d2_t4", "sentence": "We finally figured out why the update failed to install.", "hint_zh": "我们终于查清了更新安装失败的原因。", "focus_words": ["figured", "install"], "expression": {"phrase": "figure out why...", "note": "查明原因"}},
        ],
    },
    3: {
        "choices": [
            {
                "id": "d3_c1",
                "kind": "nuance",
                "prompt": "The author ____ that urban density reduces emissions, backing it with ten years of transit data.",
                "options": ["guesses", "demonstrates", "insinuates", "wonders"],
                "answer": 1,
                "explanation": "后半句有十年数据支撑，应用 demonstrates（用证据表明），而非猜测或暗指。",
                "expression": {"phrase": "demonstrate ... backing it with data", "before": "say ... with data", "after": "demonstrates that..., backing it with...", "note": "有实证支撑的动词选择"},
            },
            {
                "id": "d3_c2",
                "kind": "concision",
                "prompt": "Which sentence says the same thing with the sharpest concision?",
                "options": [
                    "At this point in time, we are not in a position to make a final commitment.",
                    "Right now, we can't commit.",
                    "We cannot commit ourselves at the present moment in time.",
                    "Currently at this moment, commitment is impossible to be made by us.",
                ],
                "answer": 1,
                "explanation": "删去 At this point in time / not in a position to 等官腔填充词。",
                "expression": {"phrase": "can't commit right now", "before": "at this point in time, not in a position to...", "after": "Right now, we can't commit", "note": "去除官腔冗余"},
            },
            {
                "id": "d3_c3",
                "kind": "nuance",
                "prompt": "Choose the word that signals cautious skepticism rather than full agreement:",
                "options": ["proves", "confirms", "purports", "establishes"],
                "answer": 2,
                "explanation": "purport to do 指「自称、声称」，带有保留甚至怀疑态度。",
                "expression": {"phrase": "purport to", "before": "say (when skeptical)", "after": "purports to solve...", "note": "表达审慎怀疑的动词"},
            },
            {
                "id": "d3_c4",
                "kind": "structure",
                "prompt": "Which opening avoids repetitive 'I think' in an analytical paragraph?",
                "options": [
                    "I think that privacy matters more than speed.",
                    "I personally think privacy is more important.",
                    "Privacy carries greater weight here than sheer speed.",
                    "In my personal opinion, I think privacy matters.",
                ],
                "answer": 2,
                "explanation": "直接以核心概念作主语并用 carry greater weight，客观且有力。",
                "expression": {"phrase": "carry greater weight than", "before": "I think A is more important than B", "after": "A carries greater weight than B", "note": "客观比较权重"},
            },
            {
                "id": "d3_c5",
                "kind": "nuance",
                "prompt": "A policy may succeed in the short term yet ____ deeper inequalities over time.",
                "options": ["entrench", "decorate", "simplify", "borrow"],
                "answer": 0,
                "explanation": "entrench 指使（问题、不平等、观念）根深蒂固、进一步固化。",
                "expression": {"phrase": "entrench inequalities", "before": "make inequalities stay longer", "after": "entrench deeper inequalities", "note": "固化结构性问题"},
            },
            {
                "id": "d3_c6",
                "kind": "logic",
                "prompt": "Which phrase best introduces a counterexample without sounding hostile?",
                "options": [
                    "You are completely wrong because...",
                    "That correlation holds in large cities; rural districts, however, tell a different story.",
                    "Nobody believes that except you.",
                    "Anyway, let's ignore that point.",
                ],
                "answer": 1,
                "explanation": "先界定原结论成立范围，再用 however 引出反例区域，论证严密。",
                "expression": {"phrase": "hold in X; Y, however, tells a different story", "before": "That's wrong because...", "after": "That holds in X; Y, however, tells a different story", "note": "限定范围后再反驳"},
            },
            {
                "id": "d3_c7",
                "kind": "collocation",
                "prompt": "The committee's findings ____ serious questions about oversight.",
                "options": ["raise", "rise", "lift", "grow"],
                "answer": 0,
                "explanation": "raise questions 是固定搭配，rise 为不及物动词。",
                "expression": {"phrase": "raise serious questions about", "before": "rise questions / make questions", "after": "raise serious questions about...", "note": "引发质疑固定搭配"},
            },
            {
                "id": "d3_c8",
                "kind": "nuance",
                "prompt": "Select the best contrast pair:",
                "options": [
                    "While the interface is intuitive, the underlying pricing remains opaque.",
                    "Because the interface is intuitive, therefore pricing is dark.",
                    "Although the interface is intuitive, yet pricing is not clear.",
                    "The interface is intuitive, however pricing is opaque.",
                ],
                "answer": 0,
                "explanation": "While ... intuitive, ... opaque 用词精准且句法严谨；however 不能直接用逗号连接两独立分句。",
                "expression": {"phrase": "intuitive vs opaque", "before": "easy vs unclear", "after": "While X is intuitive, Y remains opaque", "note": "产品/制度评价对比词"},
            },
        ],
        "dictations": [
            {"id": "d3_t1", "sentence": "The study contends that sleep debt quietly erodes judgment.", "hint_zh": "该研究认为睡眠不足会悄然侵蚀判断力。", "focus_words": ["contends", "erodes"], "expression": {"phrase": "quietly erodes judgment", "note": "潜移默化削弱"}},
            {"id": "d3_t2", "sentence": "While the premise is compelling, the evidence remains thin.", "hint_zh": "尽管前提颇具说服力，但证据依然单薄。", "focus_words": ["compelling", "remains"], "expression": {"phrase": "the evidence remains thin", "note": "论证证据单薄"}},
            {"id": "d3_t3", "sentence": "Short-term fixes rarely address structural bottlenecks.", "hint_zh": "短期修补很少能解决结构性瓶颈。", "focus_words": ["rarely", "structural"], "expression": {"phrase": "structural bottlenecks", "note": "结构性瓶颈"}},
            {"id": "d3_t4", "sentence": "Her analysis distills a messy debate into three clear trade-offs.", "hint_zh": "她的分析把一场混乱的争论提炼为三个清晰的权衡。", "focus_words": ["distills", "trade-offs"], "expression": {"phrase": "distill ... into clear trade-offs", "note": "提炼复杂争论"}},
        ],
    },
    4: {
        "choices": [
            {
                "id": "d4_c1",
                "kind": "style",
                "prompt": "Which sentence achieves the cleanest rhythm and verb precision?",
                "options": [
                    "Nostalgia makes the past look very good and hides all the bad parts.",
                    "Nostalgia edits the past, smoothing over the friction that once defined it.",
                    "Nostalgia is a feeling that changes how we remember old times nicely.",
                    "Past things look better because nostalgia always forgets hard stuff.",
                ],
                "answer": 1,
                "explanation": "edits the past 与 smoothing over the friction 用剪辑隐喻替代平铺直叙。",
                "expression": {"phrase": "edit the past / smooth over friction", "before": "make the past look good", "after": "Nostalgia edits the past, smoothing over its friction", "note": "动词隐喻提升文采"},
            },
            {
                "id": "d4_c2",
                "kind": "style",
                "prompt": "Choose the strongest closing sentence for an essay on attention:",
                "options": [
                    "So we really need to protect our attention every day.",
                    "In conclusion, attention is a very important resource for humans.",
                    "What we give our attention to, quietly and cumulatively, becomes our life.",
                    "Therefore, people should stop looking at phones too much.",
                ],
                "answer": 2,
                "explanation": "去掉 In conclusion / Therefore 等标签，以主语从句收束，克制且有余味。",
                "expression": {"phrase": "quietly and cumulatively", "before": "slowly day by day", "after": "quietly and cumulatively", "note": "散文收束节奏副词"},
            },
            {
                "id": "d4_c3",
                "kind": "grammar",
                "prompt": "Which sentence handles the subjunctive / inversion cleanly?",
                "options": [
                    "Were the city to abandon its night buses, shift workers would bear the brunt.",
                    "If the city were abandon its night buses, workers will bear it.",
                    "Was the city to abandon its night buses, workers bore the brunt.",
                    "Were the city abandoned its night buses, workers would bear.",
                ],
                "answer": 0,
                "explanation": "Were + 主语 + to do 是优雅的虚拟条件倒装；bear the brunt 指「首当其冲」。",
                "expression": {"phrase": "bear the brunt", "before": "suffer the most", "after": "shift workers would bear the brunt", "note": "首当其冲承受冲击"},
            },
            {
                "id": "d4_c4",
                "kind": "nuance",
                "prompt": "The memoir resists easy ____; it neither condemns nor excuses the father.",
                "options": ["verdicts", "tables", "greetings", "habits"],
                "answer": 0,
                "explanation": "resist easy verdicts（拒绝廉价定论）贴合后半句不谴责也不开脱的克制态度。",
                "expression": {"phrase": "resist easy verdicts", "before": "not give simple judgments", "after": "resist easy verdicts", "note": "文学评论高级表达"},
            },
            {
                "id": "d4_c5",
                "kind": "concision",
                "prompt": "Trim the fat from: 'It is undeniable that the museum's new wing is visually very striking.'",
                "options": [
                    "Undeniably, the museum's new wing is very striking visually.",
                    "The museum's new wing commands attention on sight.",
                    "Nobody can deny the visual strikingness of the new wing.",
                    "It cannot be denied that the new wing looks striking.",
                ],
                "answer": 1,
                "explanation": "直接砍掉 It is undeniable that 和 very，用 commands attention 一锤定音。",
                "expression": {"phrase": "command attention", "before": "be visually very striking", "after": "commands attention on sight", "note": "删去假强调套话"},
            },
            {
                "id": "d4_c6",
                "kind": "style",
                "prompt": "Which metaphor is internally consistent rather than mixed?",
                "options": [
                    "We must steer this ship through the mountain peak before the deadline.",
                    "The argument's foundation cracks under closer scrutiny.",
                    "Her career took flight and put down deep roots in the sky.",
                    "The orchestra painted a loud flavor on the stage.",
                ],
                "answer": 1,
                "explanation": "foundation 与 cracks 属于同一建筑隐喻域，其余选项均混杂了不兼容意象。",
                "expression": {"phrase": "crack under closer scrutiny", "before": "fail when checked carefully", "after": "The foundation cracks under closer scrutiny", "note": "一致的意象隐喻"},
            },
            {
                "id": "d4_c7",
                "kind": "nuance",
                "prompt": "Good editing is less about adding ornament than about ____ clutter.",
                "options": ["pruning", "inviting", "inflating", "copying"],
                "answer": 0,
                "explanation": "prune（修剪枝叶）精准对应「删繁就简」。",
                "expression": {"phrase": "less about X than about Y / prune clutter", "before": "not add things, just delete messy words", "after": "less about ornament than about pruning clutter", "note": "修辞对比句式"},
            },
            {
                "id": "d4_c8",
                "kind": "register",
                "prompt": "Which phrasing fits an academic abstract rather than an op-ed?",
                "options": [
                    "Let's be honest: this algorithm is broken.",
                    "Our results indicate a statistically modest yet consistent gain across cohorts.",
                    "You'd be shocked by how well this model works!",
                    "Clearly, everyone else got it completely wrong.",
                ],
                "answer": 1,
                "explanation": "indicate a statistically modest yet consistent gain 符合学术摘要的克制与可复核语域。",
                "expression": {"phrase": "a modest yet consistent gain", "before": "a small but good improvement", "after": "indicate a modest yet consistent gain", "note": "学术摘要克制措辞"},
            },
        ],
        "dictations": [
            {"id": "d4_t1", "sentence": "Restraint, rather than volume, gives prose its lasting authority.", "hint_zh": "赋予散文持久权威感的，是克制而非声量。", "focus_words": ["Restraint", "authority"], "expression": {"phrase": "restraint, rather than volume", "note": "对比强调克制之美"}},
            {"id": "d4_t2", "sentence": "Were the archive to close, decades of local memory would vanish.", "hint_zh": "倘若档案馆关闭，数十年的地方记忆便会消散。", "focus_words": ["archive", "vanish"], "expression": {"phrase": "Were X to..., Y would...", "note": "虚拟倒装条件句"}},
            {"id": "d4_t3", "sentence": "She distills complex legal disputes into crisp, readable narratives.", "hint_zh": "她将繁复的法律纠纷提炼成利落可读的叙事。", "focus_words": ["disputes", "crisp"], "expression": {"phrase": "crisp, readable narratives", "note": "利落可读的叙事"}},
            {"id": "d4_t4", "sentence": "The essay resists easy verdicts, letting ambiguity do the work.", "hint_zh": "这篇文章拒绝廉价定论，让留白自己发声。", "focus_words": ["verdicts", "ambiguity"], "expression": {"phrase": "resist easy verdicts", "note": "拒绝非黑即白的定论"}},
        ],
    },
}


def _pick_drill_pool(
    items: list[dict],
    count: int,
    done_set: set[str],
    weak_prompts: set[str],
    key_fn,
) -> tuple[list[dict], list[dict], int]:
    """优先从未做题中抽取（匹配错题置顶），返回 (picked_unseen, remaining_seen_shuffled, need_more)。"""
    unseen = [copy.deepcopy(it) for it in items if str(it.get("id") or "") not in done_set]
    seen = [copy.deepcopy(it) for it in items if str(it.get("id") or "") in done_set]
    random.shuffle(unseen)
    random.shuffle(seen)

    picked = unseen[:count]
    if weak_prompts and unseen:
        prioritized = [it for it in unseen if key_fn(it)]
        if prioritized:
            pri_ids = {str(it.get("id") or "") for it in prioritized}
            rest = [it for it in picked if str(it.get("id") or "") not in pri_ids]
            picked = (prioritized + rest)[:count]
    need_more = max(0, count - len(picked))
    return picked, seen, need_more


def _format_drill_question(item: dict, qtype: str, *, source: str = "local", already_done: bool = False) -> dict:
    if qtype == "dictation":
        return {
            "id": item["id"],
            "qtype": "dictation",
            "kind": "dictation",
            "prompt": "听写句子（可切换英音/美音与语速）：",
            "sentence": item["sentence"],
            "hint_zh": item["hint_zh"],
            "focus_words": item.get("focus_words") or [],
            "expression": item.get("expression"),
            "source": source,
            "already_done": bool(already_done),
        }
    return {
        "id": item["id"],
        "qtype": "choice",
        "kind": item["kind"],
        "prompt": item["prompt"],
        "options": item["options"],
        "answer": item["answer"],
        "explanation": item["explanation"],
        "expression": item.get("expression"),
        "source": source,
        "already_done": bool(already_done),
    }


def _build_drill_parts(
    unit_id: str,
    weak_items: list[dict] | None = None,
    mode: str = "lesson",
    done_ids: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict:
    meta = get_eng_unit_meta(unit_id)
    stage = int(meta.get("stage", get_eng_stage_for_unit(unit_id)))
    bank = ENG_DRILL_BANK.get(stage, ENG_DRILL_BANK[0])
    is_exam = mode == "exam" or str(unit_id).endswith(".exam")
    n_choice = 5 if is_exam else 4
    n_dict = 3 if is_exam else 2
    done_set = {str(x).strip() for x in (done_ids or []) if str(x or "").strip()}
    weak_prompts = {str(w.get("prompt") or "").strip() for w in (weak_items or []) if str(w.get("prompt") or "").strip()}

    picked_c, seen_c, need_c = _pick_drill_pool(
        bank["choices"],
        n_choice,
        done_set,
        weak_prompts,
        lambda c: c.get("prompt") in weak_prompts,
    )
    picked_d, seen_d, need_d = _pick_drill_pool(
        bank["dictations"],
        n_dict,
        done_set,
        weak_prompts,
        lambda d: (d.get("prompt") in weak_prompts) or (d.get("sentence") in weak_prompts) or (d.get("text") in weak_prompts),
    )

    unseen_c_count = sum(1 for c in bank["choices"] if str(c.get("id") or "") not in done_set)
    unseen_d_count = sum(1 for d in bank["dictations"] if str(d.get("id") or "") not in done_set)
    bank_total = len(bank["choices"]) + len(bank["dictations"])
    bank_done = bank_total - unseen_c_count - unseen_d_count

    return {
        "meta": meta,
        "stage": stage,
        "is_exam": is_exam,
        "n_choice": n_choice,
        "n_dict": n_dict,
        "done_set": done_set,
        "picked_choices": picked_c,
        "picked_dicts": picked_d,
        "seen_choices": seen_c,
        "seen_dicts": seen_d,
        "need_choices": need_c,
        "need_dictations": need_d,
        "bank_total": bank_total,
        "bank_done": bank_done,
        "unseen_choices_count": unseen_c_count,
        "unseen_dicts_count": unseen_d_count,
        "done_choice_prompts": [str(c.get("prompt") or "") for c in bank["choices"] if str(c.get("id") or "") in done_set],
        "done_dict_sentences": [str(d.get("sentence") or "") for d in bank["dictations"] if str(d.get("id") or "") in done_set],
    }


def generate_english_drill_session(
    unit_id: str,
    weak_items: list[dict] | None = None,
    mode: str = "lesson",
    done_ids: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict:
    parts = _build_drill_parts(unit_id, weak_items=weak_items, mode=mode, done_ids=done_ids)
    meta = parts["meta"]
    need_c = parts["need_choices"]
    need_d = parts["need_dictations"]
    selected_choices = list(parts["picked_choices"]) + list(parts["seen_choices"][:need_c])
    selected_dicts = list(parts["picked_dicts"]) + list(parts["seen_dicts"][:need_d])

    done_set = parts["done_set"]
    questions: list[dict] = [
        _format_drill_question(c, "choice", source="local", already_done=(str(c.get("id") or "") in done_set))
        for c in selected_choices
    ]
    questions.extend(
        _format_drill_question(d, "dictation", source="local", already_done=(str(d.get("id") or "") in done_set))
        for d in selected_dicts
    )

    return {
        "course": "english",
        "track": "drill",
        "unit": str(unit_id),
        "stage": parts["stage"],
        "mode": "exam" if parts["is_exam"] else "lesson",
        "title": meta["title"],
        "focus": meta.get("drill_focus") or meta.get("focus") or "",
        "questions": questions,
        "auto_generated": True,
        "source": "local",
        "bank_exhausted": (need_c > 0 or need_d > 0),
        "bank_progress": {"done": parts["bank_done"], "total": parts["bank_total"]},
        "unseen_counts": {"choices": parts["unseen_choices_count"], "dictations": parts["unseen_dicts_count"]},
        "seen_fallback_counts": {"choices": need_c, "dictations": need_d},
    }


# ---------------------------------------------------------------------------
# 轨 B：内置分级写作任务库（无自由选材，严格分级）
# ---------------------------------------------------------------------------

ENG_WRITING_TASKS: dict[str, dict] = {
    "0.1": {
        "task_id": "ew_0_1",
        "title": "给朋友发一条周末计划消息",
        "scenario_zh": "你的朋友 Maya 刚问你这周末打算怎么安排，还顺便问你要不要一起喝咖啡。用简单自然的英文回复她。",
        "source_excerpt": "Hey! Any plans for this weekend? I'm thinking about grabbing coffee on Saturday afternoon if you're free.",
        "prompt_en": "Reply to Maya with your Saturday and Sunday plans, and say whether you can meet her for coffee.",
        "required_points": ["说明周六与周日各自计划", "明确回应周六下午是否能喝咖啡", "至少自然用到一个时间或地点搭配"],
        "target_expressions": ["grab coffee", "spend time", "sound good", "on Saturday afternoon"],
        "natural_exemplar": "Hi Maya! On Saturday morning I plan to clean my desk and do some grocery shopping. I'm free in the afternoon, so grabbing coffee sounds great! On Sunday I'll probably stay home and read a book. See you Saturday!",
        "advanced_exemplar": "Hey Maya! Saturday morning is for errands, but my afternoon is wide open—I'd love to grab coffee around three. Sunday will be a quiet recharge day at home with a good book. Let me know what spot works for you!",
        "keywords": ["saturday", "sunday", "coffee", "weekend", "free", "afternoon"],
    },
    "0.2": {
        "task_id": "ew_0_2",
        "title": "记录昨天发生的一件小意外",
        "scenario_zh": "用一般过去时写一段小日记：昨天出门忘带钥匙或伞，后来怎么解决的。",
        "source_excerpt": "Prompt: Write a short note about a small problem you ran into yesterday and how you handled it.",
        "prompt_en": "Describe what went wrong yesterday, how you felt, and how you solved it using past tense.",
        "required_points": ["交代时间与具体小意外", "保持过去时态一致", "写明最后的解决办法"],
        "target_expressions": ["forgot to", "rained heavily", "had to", "in the end"],
        "natural_exemplar": "Yesterday morning I left home in a hurry and forgot to take my umbrella. When I got off the subway, it started to rain heavily. I waited at the exit for ten minutes and bought a cheap umbrella from a small shop nearby. In the end, I arrived on time.",
        "advanced_exemplar": "I rushed out yesterday morning without my umbrella, and of course a heavy downpour caught me right outside the subway station. Rather than getting soaked, I ducked into a corner convenience store, picked up a spare umbrella, and still made it to work on time.",
        "keywords": ["yesterday", "forgot", "rain", "umbrella", "ended", "solved"],
    },
    "0.3": {
        "task_id": "ew_0_3",
        "title": "礼貌请同事帮忙核对一份文件",
        "scenario_zh": "你需要同事 Leo 今天下班前帮忙看一眼会议纪要里的数字，注意语气礼貌不要像下命令。",
        "source_excerpt": "Context: You finished drafting the weekly meeting notes, and you need Leo to double-check the budget numbers before 5 PM.",
        "prompt_en": "Write a short, polite message to Leo asking him to review the numbers before 5 PM.",
        "required_points": ["说明需要核对的内容", "礼貌给出截止时间（下午五点前）", "加上感谢语"],
        "target_expressions": ["Could you", "when you have a minute", "double-check", "I'd really appreciate it"],
        "natural_exemplar": "Hi Leo, I just finished the weekly meeting notes. Could you double-check the budget numbers when you have a minute? I need to send them out before 5 PM today. Thank you so much for your help!",
        "advanced_exemplar": "Hi Leo, I've wrapped up the draft for this week's meeting notes. Would you mind taking a quick look at the budget figures before 5 PM? No rush on the rest of the text—I'd really appreciate a second pair of eyes on the numbers.",
        "keywords": ["leo", "check", "numbers", "5 pm", "thank", "appreciate"],
    },
    "0.4": {
        "task_id": "ew_0_4",
        "title": "解释为什么你决定早睡一小时",
        "scenario_zh": "最近熬夜让你白天很累，你决定今晚起早睡一小时。写一段话说明原因和打算。",
        "source_excerpt": "Context: Staying up late has made your mornings exhausting. Explain why you are changing your sleep schedule.",
        "prompt_en": "Explain why you decided to go to bed an hour earlier and what changes you expect.",
        "required_points": ["说明熬夜带来的困扰", "不能把 because 和 so 连用", "写出早睡后的期待变化"],
        "target_expressions": ["stay up late", "feel tired", "decide to", "as a result"],
        "natural_exemplar": "Recently I stayed up too late looking at my phone, so I felt tired every morning. Because I want to focus better during the day, I decided to go to bed an hour earlier starting tonight. I hope I will wake up with more energy.",
        "advanced_exemplar": "Scrolling late at night has left me sluggish every morning. Since I want sharper focus during the day, I'm moving my bedtime up by an hour starting tonight. Hopefully, a full night's rest will make mornings feel much lighter.",
        "keywords": ["sleep", "late", "tired", "earlier", "energy", "focus"],
    },
    "0.exam": {
        "task_id": "ew_0_exam",
        "title": "Stage 0 综合任务：周末改约与日常说明",
        "scenario_zh": "你原本和朋友约好周六去看展，但临时加班/有事需要改到周日，写一段礼貌且清楚的消息。",
        "source_excerpt": "Friend's text: Hey! Still on for the art exhibition this Saturday morning?",
        "prompt_en": "Apologize politely, explain why Saturday morning no longer works, and propose Sunday afternoon instead.",
        "required_points": ["礼貌致歉", "说明周六上午临时有事", "提出周日下午替代时间"],
        "target_expressions": ["I'm really sorry", "something came up", "make it on", "does Sunday work"],
        "natural_exemplar": "Hi! I'm really sorry, but something came up at work, so I can't make it on Saturday morning. I still really want to see the exhibition with you. Does Sunday afternoon around two work for you? Let me know!",
        "advanced_exemplar": "Hey! So sorry to do this last minute, but an urgent task just came up for Saturday morning and I won't be able to make it. Would you be up for pushing the exhibition to Sunday afternoon instead? Around two o'clock works great on my end.",
        "keywords": ["sorry", "saturday", "sunday", "exhibition", "work", "afternoon"],
    },
    "1.1": {
        "task_id": "ew_1_1",
        "title": "用自然英文分享一个你最近养成的习惯",
        "scenario_zh": "避开 very like / learn knowledge / open the phone 等中式直译，聊聊你最近在坚持的小习惯。",
        "source_excerpt": "Prompt: Share one small daily habit you enjoy and explain why it helps you.",
        "prompt_en": "Describe a small habit you enjoy, avoiding Chinglish like 'very like' or 'learn knowledge'.",
        "required_points": ["描述具体习惯与频率", "解释它带来的真实好处", "避免逐字直译动词"],
        "target_expressions": ["really into", "pick up", "clear my head", "stick with"],
        "natural_exemplar": "Over the past month, I've picked up the habit of taking a twenty-minute walk right after dinner without my phone. I really enjoy the quiet time because it helps clear my head after staring at a screen all day. It is simple, so it has been easy to stick with.",
        "advanced_exemplar": "For the past few weeks, I've made a point of taking a twenty-minute phone-free walk after dinner. Stepping away from screens gives my eyes a break and helps me unwind, which makes it surprisingly easy to stick with even on busy weekdays.",
        "keywords": ["habit", "enjoy", "help", "daily", "time", "week"],
    },
    "1.2": {
        "task_id": "ew_1_2",
        "title": "向新搬来的朋友推荐你常去的街区角落",
        "scenario_zh": "用 there is/are 和 It takes / It is worth 等自然句型，介绍你住处附近一个安静适合看书或散步的地方。",
        "source_excerpt": "Friend: I just moved to your neighborhood! Any quiet spots nearby where I can read or unwind?",
        "prompt_en": "Recommend a quiet local spot using natural existential sentences (there are, it takes, it's worth).",
        "required_points": ["用 there is/are 介绍环境设施（禁止 there have）", "说明过去需要多久或值不值得去", "写出推荐理由"],
        "target_expressions": ["There are", "It only takes", "worth checking out", "plenty of"],
        "natural_exemplar": "Welcome to the neighborhood! There is a small park with a quiet café right behind the library. It only takes five minutes to walk there from the main street. Inside, there are plenty of wooden tables and good natural light, so it's definitely worth checking out on weekends.",
        "advanced_exemplar": "Welcome to the area! Just behind the public library, there's a quiet pocket park with a sunlit café tucked in the corner. It's only a five-minute walk from the station, and with plenty of window seats and decent pour-over coffee, it's well worth a slow Saturday morning.",
        "keywords": ["there", "walk", "quiet", "worth", "minutes", "neighborhood"],
    },
    "1.3": {
        "task_id": "ew_1_3",
        "title": "转述一条学习建议并说说你的看法",
        "scenario_zh": "读下面这段英文建议，用自己的话转述核心意思（不要照抄原句），再写两句你的真实体会。",
        "source_excerpt": "Advice: Studying for two hours once a week rarely beats fifteen minutes of focused review every day, because memory fades quickly between long gaps.",
        "prompt_en": "Paraphrase the study advice in your own words and share whether it matches your own experience.",
        "required_points": ["用自己的话转述「高频短时胜过低频长时」", "不照抄原句词组", "结合自身经验回应"],
        "target_expressions": ["In other words", "consistent practice", "fade quickly", "in my experience"],
        "natural_exemplar": "The advice points out that practicing for a short time every day works much better than cramming once a week. When we wait too long between sessions, we forget most of what we studied. In my experience, spending fifteen minutes daily keeps things fresh without feeling overwhelming.",
        "advanced_exemplar": "Rather than marathon weekend sessions, daily bite-sized practice wins out because it prevents knowledge from slipping away between long breaks. That certainly rings true for me: fifteen focused minutes a day feels manageable and sticks far better than a two-hour cram.",
        "keywords": ["daily", "short", "memory", "practice", "experience", "better"],
    },
    "1.4": {
        "task_id": "ew_1_4",
        "title": "权衡买电子书阅读器还是继续读纸质书",
        "scenario_zh": "用 although / despite / unless 等让步或条件句，比较两者的利弊并给出你的选择。",
        "source_excerpt": "Prompt: E-readers are light and convenient, while paper books feel tactile and keep you away from chargers.",
        "prompt_en": "Weigh the pros and cons of e-readers versus paper books using concession (although/despite) and explain your choice.",
        "required_points": ["用 despite 或 although 做一次让步转折", "对比便携性与阅读体验", "给出明确结论"],
        "target_expressions": ["Despite the convenience", "Although", "on the other hand", "unless"],
        "natural_exemplar": "E-readers are great for travel because you can carry hundreds of books in one light device. However, despite their convenience, I still prefer paper books at home. Although paper books take up more space, turning real pages helps me focus better and rest my eyes.",
        "advanced_exemplar": "Despite the obvious appeal of carrying an entire library in a slim e-reader, I still reach for paper books whenever I'm reading at home. Although print editions are bulkier to pack, their tactile pages keep me grounded in the text—unless I'm boarding a long flight, paper wins every time.",
        "keywords": ["despite", "although", "paper", "convenient", "books", "prefer"],
    },
    "1.exam": {
        "task_id": "ew_1_exam",
        "title": "Stage 1 综合任务：回应朋友的效率困惑",
        "scenario_zh": "朋友抱怨自己每天列很长待办清单却总做不完，写一段自然、无中式腔的回复建议。",
        "source_excerpt": "Friend: I write down ten tasks every morning, and by night I feel awful because I barely finish three of them.",
        "prompt_en": "Reply with practical encouragement, paraphrase why ten tasks is too many, and suggest a simpler routine.",
        "required_points": ["共情并转述问题核心", "避开 there have / very / discuss about 等中式表达", "给出一条可落地的建议"],
        "target_expressions": ["make sense", "bite off more than", "focus on", "instead of"],
        "natural_exemplar": "It is completely normal to feel frustrated when a long list stays unfinished. Ten tasks in one day is simply too much, so your energy gets spread too thin. Instead of listing everything, try picking just three priorities each morning. Once those are done, anything else feels like a bonus.",
        "advanced_exemplar": "No wonder you feel drained—cramming ten items onto a daily list sets you up to feel behind before noon. Rather than trying to tackle everything at once, narrow your morning list down to three real priorities. Finishing what actually matters beats chasing an endless checklist.",
        "keywords": ["list", "three", "tasks", "instead", "focus", "finish"],
    },
    "2.1": {
        "task_id": "ew_2_1",
        "title": "职场邮件：礼貌请求推迟项目交付",
        "scenario_zh": "由于上游数据今天才到位，你需要在职场邮件中向项目负责人 Rachel 请求把明天的初稿延后两天。",
        "source_excerpt": "Context: Upstream data arrived two days late. You need to email your lead, Rachel, to push tomorrow's draft deadline to Thursday.",
        "prompt_en": "Write a concise, professional email to Rachel explaining the delay and proposing a new deadline.",
        "required_points": ["保持职场得体语域（不生硬也不太随意）", "客观说明上游延误原因", "给出明确新截止日并询问是否可行"],
        "target_expressions": ["Just a quick heads-up", "Given that", "push the deadline", "work on your end"],
        "natural_exemplar": "Hi Rachel, I wanted to give you a quick heads-up regarding tomorrow's draft. Given that the upstream data only arrived this morning, I will need a bit more time to run the final checks. Would it work on your end if I send over the complete draft by Thursday afternoon instead? Thanks for understanding.",
        "advanced_exemplar": "Hi Rachel, Quick update on tomorrow's draft: since the upstream dataset came in two days behind schedule, I won't be able to wrap up validation by tomorrow without cutting corners. Would pushing the handoff to Thursday at 3 PM work on your end? Happy to share a rough outline today if that helps.",
        "keywords": ["rachel", "draft", "data", "thursday", "deadline", "work"],
    },
    "2.2": {
        "task_id": "ew_2_2",
        "title": "跟进排查一个反复出错的共享流程",
        "scenario_zh": "给团队发一条简短同步，说明你们已经查清上周报错原因，并列出一两步后续改进（尽量自然用上短语动词）。",
        "source_excerpt": "Context: Your team finally found why the shared export script kept failing last week—a timezone mismatch in old records.",
        "prompt_en": "Write a team update summarizing what caused the bug, how you fixed it, and what to watch out for next.",
        "required_points": ["自然使用至少两个短语动词（如 figure out / follow up / clean up）", "清晰交代原因与修复", "给出后续防错措施"],
        "target_expressions": ["figured out", "turned out", "clean up", "follow up"],
        "natural_exemplar": "Hi team, we finally figured out why the export script kept failing last week. It turned out that several older records had mismatched timezones. We've cleaned up the bad entries and added a quick check before export. I'll follow up tomorrow after tonight's scheduled run to confirm everything stays green.",
        "advanced_exemplar": "Quick wrap-up on last week's export failures: we tracked the root cause down to legacy records carrying inconsistent timezone tags. After patching the parser and cleaning up the affected rows, the pipeline is back on track. I'll follow up tomorrow morning once tonight's batch wraps up.",
        "keywords": ["team", "export", "timezone", "fixed", "follow", "figured"],
    },
    "2.3": {
        "task_id": "ew_2_3",
        "title": "在方案讨论中表达委婉保留意见",
        "scenario_zh": "同事提议在页面上加一个全屏弹窗引导新功能，你担心会打扰老用户，用建设性语气提出保留意见并给替代方案。",
        "source_excerpt": "Colleague's proposal: Let's add a full-screen pop-up every time users open the app this month so nobody misses the new feature.",
        "prompt_en": "Respond constructively: acknowledge the goal, raise your concern about user fatigue, and suggest a lighter alternative.",
        "required_points": ["先肯定对方希望提升曝光的目标", "委婉提出全屏弹窗打扰老用户的顾虑", "提出更轻量的替代方案"],
        "target_expressions": ["I see where you're coming from", "One concern is", "get in the way", "a lighter touch"],
        "natural_exemplar": "I see where you're coming from—making sure users notice the new feature is definitely important. One concern I have, though, is that a repeated full-screen pop-up might frustrate returning users and get in the way of their workflow. Could we try a small banner at the top instead, or show the prompt only once?",
        "advanced_exemplar": "I completely get the push for visibility here. My only hesitation with a recurring full-screen modal is that it risks irritating regulars who just want to get straight to work. What if we test a dismissible top banner—or limit the modal to a one-time intro—so we guide newcomers without slowing everyone else down?",
        "keywords": ["concern", "users", "pop-up", "banner", "instead", "visibility"],
    },
    "2.4": {
        "task_id": "ew_2_4",
        "title": "写一段紧凑的书评或电影短评",
        "scenario_zh": "评价一部你虚构或真实了解的作品，用非限定从句或分词短语把背景和评价自然揉在一起。",
        "source_excerpt": "Prompt: Write a short review of a film or book, highlighting both what works and one minor flaw.",
        "prompt_en": "Write a cohesive short review combining background and critique without choppy, repetitive sentences.",
        "required_points": ["用分词短语或定语从句整合信息", "点出一个明确优点和一个克制不足", "语言流畅有评价感"],
        "target_expressions": ["Set in", "stands out", "falls slightly short", "well worth"],
        "natural_exemplar": "Set in a quiet coastal town, the film tells a slow-burning story about two estranged sisters. What stands out most is the understated acting, which lets small silences carry real weight. While the middle act drags a little, the ending brings everything together gracefully, making it well worth watching.",
        "advanced_exemplar": "Anchored by two remarkably restrained performances, this quiet coastal drama traces the fragile truce between estranged sisters. The script trusts silence over melodrama, giving every small gesture room to land. Though the pacing sags slightly in the second act, its unsentimental finale lingers long after the credits roll.",
        "keywords": ["film", "book", "story", "pacing", "worth", "stands"],
    },
    "2.exam": {
        "task_id": "ew_2_exam",
        "title": "Stage 2 综合任务：跨部门协调与委婉调整",
        "scenario_zh": "合作方想提前一周上线联名页面，你认为测试时间不够，需要写一封既顾及合作关系又守住质量底线的回复。",
        "source_excerpt": "Partner email: Can we move the launch up by one week to catch the holiday traffic?",
        "prompt_en": "Reply professionally: welcome the holiday goal, explain why cutting QA time is risky, and propose a staged rollout.",
        "required_points": ["语气得体合作", "用短语动词与缓冲句表达风险", "提出分阶段或折中方案"],
        "target_expressions": ["appreciate the enthusiasm", "cut corners", "iron out", "meet halfway"],
        "natural_exemplar": "Thanks for bringing this up—catching the holiday traffic definitely makes sense. That said, moving the launch up a full week leaves almost no time to iron out edge cases in checkout. Rather than rushing the whole release, could we meet halfway and launch a lightweight preview page first while keeping full checkout for the original date?",
        "advanced_exemplar": "Thanks for flagging the holiday window—it's a smart opportunity to capture. My concern with pulling the full launch forward by a week is that it squeezes our QA buffer, leaving little room to iron out payment bugs. Could we split the difference: ship the landing teaser early for sign-ups, and hold full checkout until next week once testing wraps up?",
        "keywords": ["launch", "holiday", "week", "testing", "instead", "concern"],
    },
    "3.1": {
        "task_id": "ew_3_1",
        "title": "客观评述一份关于「四天工作制」的报道",
        "scenario_zh": "读下面的短材料，区分报道「声称」与「已证实」的部分，用精准态度动词写一段客观分析。",
        "source_excerpt": "Brief: A pilot study of 40 startups reports a 12% drop in burnout after adopting a four-day week, though revenue figures were self-reported and covered only three months.",
        "prompt_en": "Analyze the study's findings and limitations using precise reporting verbs (contend, indicate, warrant caution).",
        "required_points": ["准确概括试点结果", "指出自报数据与周期过短两个局限", "使用至少两个精准态度词（避免通篇 say / think）"],
        "target_expressions": ["indicates", "self-reported", "warrants caution", "remains to be seen"],
        "natural_exemplar": "The pilot study indicates that a shorter workweek can meaningfully reduce employee burnout in small startups. However, two methodological limits warrant caution. Because revenue was self-reported and tracked over just three months, the data cannot rule out short-term novelty effects. Whether those gains hold across larger firms over a full year remains to be seen.",
        "advanced_exemplar": "While the pilot points to an encouraging 12% dip in burnout, its design leaves key economic questions open. Relying on self-reported revenue over a single quarter captures initial enthusiasm rather than durable productivity. Before treating the four-day week as a universal prescription, longer-horizon trials across more traditional industries are warranted.",
        "keywords": ["study", "burnout", "self-reported", "months", "caution", "limitations"],
    },
    "3.2": {
        "task_id": "ew_3_2",
        "title": "将一段冗长技术声明压缩为精炼摘要",
        "scenario_zh": "把下面这段啰嗦的声明提炼成紧凑客观的英文摘要，保留全部关键事实并删去套话。",
        "source_excerpt": "Original: Due to the fact that our cloud storage partner is performing scheduled infrastructure upgrades across three regional hubs on Sunday from 01:00 to 04:00 UTC, users may experience intermittent delays when uploading large attachments, although existing files will remain completely accessible for reading at all times.",
        "prompt_en": "Distill the announcement into a crisp, clear notice without losing any key constraint (time, impact, what still works).",
        "required_points": ["保留周日 01:00–04:00 UTC 时间窗", "说明大文件上传可能延迟", "明确现有文件仍可正常读取"],
        "target_expressions": ["scheduled maintenance", "intermittent delays", "unaffected", "remain accessible"],
        "natural_exemplar": "Scheduled maintenance by our storage partner will take place this Sunday from 01:00 to 04:00 UTC. During this three-hour window, large file uploads may see intermittent delays. Existing files will remain fully readable throughout the upgrade.",
        "advanced_exemplar": "Heads-up: upstream storage maintenance runs Sunday, 01:00–04:00 UTC. Expect occasional slowdowns on large uploads during that window; reading and downloading existing files will be unaffected.",
        "keywords": ["sunday", "01:00", "04:00", "uploads", "existing", "maintenance"],
    },
    "3.3": {
        "task_id": "ew_3_3",
        "title": "分析「算法推荐带来信息茧房还是拓宽视野」",
        "scenario_zh": "尝试用抽象主语和客观视角展开分析（尽量少用 I think），指出算法机制背后的权衡。",
        "source_excerpt": "Prompt: Recommendation algorithms claim to surface niche interests you'd never find alone, yet critics argue they trap users in predictable loops.",
        "prompt_en": "Analyze the trade-off behind recommendation feeds using an objective, analytical tone.",
        "required_points": ["避免通篇使用 I think", "兼顾发现冷门内容与陷入同质循环两面", "点出平台留存激励这一深层原因"],
        "target_expressions": ["cuts both ways", "incentive structure", "at the expense of", "reinforce"],
        "natural_exemplar": "Algorithmic curation cuts both ways. On one hand, it surfaces niche voices and specialized topics that manual search rarely uncovers. On the other, engagement-driven ranking tends to reward familiarity at the expense of surprise. Because platforms optimize for session length, feeds gradually reinforce existing preferences rather than challenging them.",
        "advanced_exemplar": "Personalization engines embody a quiet tension between discovery and predictability. While collaborative filtering excels at connecting curious readers with obscure niches, platforms optimized for watch time inevitably privilege comfort over friction. The result is rarely an airtight chamber, yet subtle nudges steadily narrow the horizon of accidental discovery.",
        "keywords": ["algorithm", "niche", "engagement", "discovery", "reinforce", "trade-off"],
    },
    "3.4": {
        "task_id": "ew_3_4",
        "title": "拆解「读书无用论」中的偷换概念",
        "scenario_zh": "针对下面这个以偏概全的观点写一段严谨反驳：先界定对方合理之处，再指出其把「即时变现」等同于「全部价值」的谬误。",
        "source_excerpt": "Claim: Reading humanities books is a waste of time because they rarely teach skills you can monetize immediately on the job market.",
        "prompt_en": "Write a measured rebuttal that exposes the narrow definition of value in the claim.",
        "required_points": ["承认职场技能确有直接回报", "指出将「即时变现」等同于「价值」的狭隘前提", "给出人文阅读长期回报的具体机制"],
        "target_expressions": ["conflates", "short-term utility", "narrow premise", "compounds over time"],
        "natural_exemplar": "While technical training certainly offers faster returns on the job market, the claim conflates immediate monetization with overall value. That narrow premise overlooks how humanities reading builds judgment, ambiguity tolerance, and persuasive writing—capacities that rarely pay off overnight yet compound steadily across a career.",
        "advanced_exemplar": "The argument rests on a false equivalence between immediate employability and genuine worth. Granting that vocational skills command quicker market returns does not render slower disciplines obsolete. Literature and history sharpen pattern recognition around human motives and institutional failure—precisely the judgment calls that resist automation and compound over decades.",
        "keywords": ["value", "skills", "conflates", "judgment", "long-term", "premise"],
    },
    "3.exam": {
        "task_id": "ew_3_exam",
        "title": "Stage 3 综合任务：压缩材料 + 审慎反驳",
        "scenario_zh": "读下面两句矛盾结论，用前 40 词精准概括核心分歧，再用后面篇幅给出你的审慎评估。",
        "source_excerpt": "Debate: Proponents argue open-book exams eliminate pointless rote memorization; opponents warn they lower baseline recall and leave students unprepared under real-time pressure.",
        "prompt_en": "First summarize the core tension concisely, then evaluate under which conditions open-book testing works best.",
        "required_points": ["前段精炼概括双方核心张力", "后段提出分场景判断（如基础事实 vs 综合应用）", "用词精准克制"],
        "target_expressions": ["core tension", "rote recall", "hinges on", "strike a balance"],
        "natural_exemplar": "The debate centers on whether open-book exams foster deeper reasoning or erode foundational recall. In practice, their value hinges on course design. For foundational fluency—such as basic anatomy or core syntax—closed-book checks ensure instant retrieval. For upper-level synthesis, however, open-book problems test real-world judgment far better than memorization.",
        "advanced_exemplar": "At stake is a trade-off between effortless recall and higher-order synthesis. Whether open-book formats elevate standards hinges less on access to notes than on question architecture: poorly written tests invite frantic page-flipping, whereas well-crafted ones force students to weigh competing evidence under time constraints—mirroring real professional judgment.",
        "keywords": ["open-book", "recall", "hinges", "synthesis", "design", "balance"],
    },
    "4.1": {
        "task_id": "ew_4_1",
        "title": "特稿开篇：写一个有呼吸感的深夜城市片段",
        "scenario_zh": "用长短句交错和精准动词写一段特稿式开篇（比如深夜末班地铁、凌晨面包店或雨夜便利店），避免形容词堆砌。",
        "source_excerpt": "Prompt: Craft a magazine-style opening scene set late at night in a city, letting concrete details and sentence rhythm set the mood.",
        "prompt_en": "Write a vivid, restrained opening paragraph that alternates longer descriptive sentences with short, decisive beats.",
        "required_points": ["至少一处长句铺陈 + 短句收束的节奏对比", "用精准动作或声音细节替代空泛形容词", "营造画面感与留白"],
        "target_expressions": ["hum", "spill onto", "stillness", "only when"],
        "natural_exemplar": "By eleven-thirty, the corner bakery smells less like sugar than warm yeast and damp pavement. Outside, rain needles the glass while a lone cyclist coasts past without pedaling. Inside, the baker slides the last tray onto the cooling rack and flips the sign. Silence settles fast. Only the refrigerator hums, keeping watch until five.",
        "advanced_exemplar": "Just past midnight, the subway platform sheds its daytime urgency and narrows to fluorescent hum and wet concrete. A late commuter leans against a tiled pillar, scrolling through half-read messages as the tunnel breathes warm air ahead of the final train. Brakes hiss. Doors part, swallow three passengers, and seal again. Within seconds, the station returns to itself.",
        "keywords": ["night", "light", "silence", "street", "train", "last"],
    },
    "4.2": {
        "task_id": "ew_4_2",
        "title": "文化随笔：谈一件被「过度优化」的事物",
        "scenario_zh": "选一个生活现象（比如散步变成刷步数、读书变成打卡页数），用克制的隐喻与动词写一段文化随笔。",
        "source_excerpt": "Prompt: Reflect on what happens when an ordinary pleasure—walking, reading, or cooking—gets turned into a metric to optimize.",
        "prompt_en": "Write an essayistic paragraph examining how quantification alters a quiet everyday pleasure.",
        "required_points": ["具体切入一种被量化的日常体验", "使用至少一个一致且克制的隐喻", "收束句子有余味，不用 In conclusion"],
        "target_expressions": ["scorecard", "quietly crowds out", "spontaneity", "reclaim"],
        "natural_exemplar": "When a simple evening walk gets strapped to a step counter, the street stops being a place to wander and turns into a scorecard. Instead of noticing how light shifts across brick walls, the mind keeps checking whether the ring has closed. Measurement promises discipline, yet quietly crowds out the aimless curiosity that made walking restorative in the first place.",
        "advanced_exemplar": "The moment a quiet habit acquires a dashboard, its center of gravity shifts. A reader who once lingered over a stubborn paragraph begins calculating pages per hour; a walker stops watching the treeline and negotiates with a wrist-bound tally. Quantification rarely announces itself as a thief, yet it trims away the unscripted detours where pleasure actually lives.",
        "keywords": ["metric", "habit", "measure", "quiet", "pleasure", "numbers"],
    },
    "4.3": {
        "task_id": "ew_4_3",
        "title": "同题双文体：先写社论锐评，再改写为克制摘要",
        "scenario_zh": "围绕「城市公共长椅减少（防露宿设计）」同一主题，第一段写 70 词有锋芒的评论，第二段写 70 词冷静中立的研究型摘要。",
        "source_excerpt": "Topic: Hostile architecture—such as divided benches and sloped ledges—designed to discourage lingering in public plazas.",
        "prompt_en": "Write two contrasting 70-word paragraphs on hostile architecture: first a sharp op-ed take, then a neutral policy-research abstract.",
        "required_points": ["明确分段体现两种文体反差", "社论段允许修辞锋芒，摘要段保持客观克制", "两段各自信息完整"],
        "target_expressions": ["under the guise of", "public commons", "empirical", "displace rather than resolve"],
        "natural_exemplar": "[Op-Ed] Divided benches pretend to be sleek design, yet their message is blunt: rest only if you can pay for a seat indoors. Stripping plazas of comfort under the guise of maintenance turns shared space into a guarded corridor, punishing elderly commuters alongside the unhoused.\n\n[Abstract] This study examines hostile street furniture across twelve transit hubs. Observational data indicate that anti-sit modifications reduce loitering by 28% locally, while displacing vulnerable populations to adjacent blocks rather than addressing underlying shelter shortages.",
        "advanced_exemplar": "[Op-Ed] A bench sliced by armrests is not a neutral piece of steel; it is a quiet eviction notice bolted into concrete. When cities engineer discomfort into the public commons, they trade civic warmth for cosmetic order—inconveniencing every tired passerby just to keep poverty out of sight.\n\n[Abstract] We evaluate defensive urban design interventions across twelve municipal plazas between 2021 and 2024. Spatial audits suggest that segmented seating alters pedestrian dwell times modestly while shifting, rather than mitigating, rough sleeping within surrounding neighborhoods.",
        "keywords": ["bench", "public", "design", "study", "space", "displace"],
    },
    "4.4": {
        "task_id": "ew_4_4",
        "title": "删繁就简：把一段平庸英文打磨至终稿质感",
        "scenario_zh": "下面是一段充满套话和弱动词的草稿，请重写它：砍掉废话，把意思表达得干净、锐利、有节奏。",
        "source_excerpt": "Bloated draft: In today's fast-paced world, it is very important for creative people to learn how to say no to too many small opportunities. If you say yes to everything, your time will be completely wasted and your best work will never happen because you are always too busy.",
        "prompt_en": "Rewrite the bloated draft from scratch into crisp, high-craft prose with zero clichés.",
        "required_points": ["彻底去掉 In today's fast-paced world / very important 等套话", "用强动词重构因果关系", "比原意更凝练且更有力量"],
        "target_expressions": ["scarcity", "dilutes", "uncluttered", "defend"],
        "natural_exemplar": "Creative work depends on what you refuse, not just what you accept. Saying yes to every modest invitation splinters your calendar into fragments too small for deep thought. Protecting unscheduled hours feels impolite in the moment, yet ambitious work rarely survives without that quiet margin.",
        "advanced_exemplar": "Original work is built on strategic refusal. Every trivial commitment that slips onto a calendar taxes the same finite reserve of attention, diluting focus until nothing demanding can take shape. Guarding blank hours looks like missed opportunity only to those who mistake motion for craft.",
        "keywords": ["refusal", "attention", "calendar", "focus", "work", "time"],
    },
    "4.exam": {
        "task_id": "ew_4_exam",
        "title": "Stage 4 终极验收：一篇微型深度短评",
        "scenario_zh": "写一篇 150 词以上的英文微型评论，探讨「为什么有些老旧工具（如钢笔、机械表或纯文本笔记）在数字时代反而让人安心」。",
        "source_excerpt": "Prompt: Why do slow, single-purpose tools—fountain pens, mechanical timers, or plain-text notebooks—still hold such appeal in an era of all-in-one apps?",
        "prompt_en": "Write a polished mini-essay (150+ words) balancing concrete observation, sharp verbs, and a memorable closing beat.",
        "required_points": ["从具体器物细节切入，不空喊怀旧口号", "点出「单一用途 / 边界清晰」如何带来心智安宁", "句式长短交错，收尾克制有力"],
        "target_expressions": ["single-purpose", "friction", "cognitive load", "unhurried"],
        "natural_exemplar": "An all-in-one app promises limitless capability, yet every icon on the screen quietly competes for a piece of your attention. Pick up a fountain pen or turn a mechanical kitchen timer, and that noise drops away. A single-purpose tool asks for nothing beyond the task in your hands. It carries no notification badge, offers no feed to refresh, and never nudges you toward another tab. That small boundary is precisely what feels restorative. Even the slight friction of uncapping a pen or scratching ink across paper slows thought just enough to make it deliberate. We do not return to analog objects out of nostalgia alone; we return because limits clarify the mind. In a world engineered to keep every channel open, a tool that does one thing—and stops there—feels less like a relic than a refuge.",
        "advanced_exemplar": "Every multipurpose screen arrives with an unspoken tax: even when you open a blank page, the rest of the internet waits a centimeter away. Single-purpose tools—a fountain pen, a brass kitchen timer, a plain-text notebook—quietly revoke that invitation. They offer no sidebars, demand no updates, and refuse to monetize your hesitation. What digital convenience calls friction is often the very boundary that steadies attention. Ink resists frantic deletion; a mechanical dial ticks out finite minutes without tempting you into another tab. Returning to such objects is rarely sentimental nostalgia. Rather, it is a quiet recognition that tools with edges protect the mind inside them. Where software promises infinite reach, a stubbornly limited instrument restores something scarcer: the luxury of doing one thing cleanly, and nothing else.",
        "keywords": ["tool", "attention", "single-purpose", "friction", "mind", "limits"],
    },
}


_REWRITE_WARMUPS = (
    {"bad": "I very like this movie because it is very interesting.", "hint": "very 不能修饰动词；interesting 可更具体", "ref": "I really enjoyed this film—its pacing kept me hooked."},
    {"bad": "Although it rained heavily, but we still went out.", "hint": "although 与 but 不能同时出现", "ref": "Although it poured, we still headed out."},
    {"bad": "According to my opinion, the price is very expensive.", "hint": "避免 according to my opinion；price 论高低", "ref": "In my view, the price is quite steep."},
    {"bad": "We discussed about this problem and returned back early.", "hint": "discuss 与 return 均不加冗余介词/副词", "ref": "We discussed the issue and headed back early."},
    {"bad": "There have many people who want to learn more knowledge.", "hint": "there be 存在句；避免 learn knowledge", "ref": "Many people are eager to deepen their understanding."},
)


def generate_english_writing_session(
    unit_id: str,
    mode: str = "lesson",
    due_expressions: list[dict] | None = None,
    done_ids: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict:
    uid = str(unit_id or "0.1")
    meta = get_eng_unit_meta(uid)
    stage = int(meta.get("stage", get_eng_stage_for_unit(uid)))
    task = copy.deepcopy(ENG_WRITING_TASKS.get(uid) or ENG_WRITING_TASKS["0.1"])
    min_words = int(meta.get("min_words") or _STAGE_MIN_WORDS.get(stage, 35))
    done_set = {str(x).strip() for x in (done_ids or []) if str(x or "").strip()}
    already_done = str(task.get("task_id") or "") in done_set

    # 表达库 SRS 回流：把到期地道表达注入本轮目标表达
    srs_items = [copy.deepcopy(x) for x in (due_expressions or [])[:3] if isinstance(x, dict) and x.get("phrase")]
    if srs_items:
        existing = list(task.get("target_expressions") or [])
        for it in srs_items:
            if it["phrase"] not in existing:
                existing.append(it["phrase"])
        task["target_expressions"] = existing

    warmup = _REWRITE_WARMUPS[stage % len(_REWRITE_WARMUPS)]
    return {
        "course": "english",
        "track": "writing",
        "unit": uid,
        "stage": stage,
        "mode": "exam" if (mode == "exam" or uid.endswith(".exam")) else "lesson",
        "unit_title": meta["title"],
        "focus": meta.get("writing_focus") or meta.get("focus") or "",
        "min_words": min_words,
        "task": task,
        "srs_review_expressions": srs_items,
        "rewrite_warmup": warmup,
        "stage_exemplar": get_eng_stage_exemplar(stage),
        "source": "local",
        "bank_exhausted": already_done,
        "already_done": already_done,
    }
