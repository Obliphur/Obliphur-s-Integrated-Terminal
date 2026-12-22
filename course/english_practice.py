# -*- coding: utf-8 -*-
"""英语素养课程新版动态练习引擎（基于 practice_spec，彻底摆脱 legacy_stage0_unit）。

职责：
1. 直接通过 get_unit_practice_spec("english", unit_id) 读取新版 0.1..0.10 / 0.exam
   （及 Stage 1–4 回退）的真实单元规约，绝不将 0.4 冠词、0.9 听写等单元串回 0.1 搭配题。
2. 支持 8 种统一训练模式：
   revisit / redo / similar / variant / targeted_weak / stretch / mixed / delayed_novel。
3. 支持 7 类动态练习形态（ENG_TASK_TYPES）：
   collocation / grammar_skeleton / dictation / dialogue_register /
   reading_cloze / translation / writing。
4. 为 Stage 0 全部 10 个单元（0.1–0.10）+ 0.exam 提供严格对齐本单元主题的本地兜底题库
   （每单元含精选选择题 + 听写句或改写/翻译/语域/阅读题 + 1 个对齐主题的写作任务）。
5. 提供 generate_english_practice_local 与 generate_english_practice_with_ai，
   输出兼容既有写作工作台与 grade_english_drill_session 的标准 session dict。
"""

from __future__ import annotations

import copy
import random
import re
import uuid
from typing import Any

from .course_ai import PERSONAL_USE_COPYRIGHT_NOTE
from .english_grader import (
    _call_english_chat,
    _extract_json_obj,
    detect_chinglish,
)
from .english_stages import (
    ENG_STAGES,
    get_eng_stage_exemplar,
    get_eng_stage_for_unit,
    generate_english_drill_session,
    generate_english_writing_session,
)
from .practice_spec import (
    build_practice_prompt_context,
    get_practice_mode_meta,
    get_unit_practice_spec,
    normalize_practice_mode,
)

# ---------------------------------------------------------------------------
# 7 类动态练习形态定义
# ---------------------------------------------------------------------------

ENG_TASK_TYPES: dict[str, dict[str, Any]] = {
    "collocation": {
        "id": "collocation",
        "label": "高频搭配",
        "desc": "高频动宾、形名固定搭配与去逐字直译辨析。",
        "track": "drill",
    },
    "grammar_skeleton": {
        "id": "grammar_skeleton",
        "label": "句型骨架",
        "desc": "完整句主谓骨架、介词、冠词、时态与标点防粘连纠偏。",
        "track": "drill",
    },
    "dictation": {
        "id": "dictation",
        "label": "自然听写",
        "desc": "语音节奏、弱读功能词、缩略形式与 -ed/-s 词尾听写。",
        "track": "drill",
    },
    "dialogue_register": {
        "id": "dialogue_register",
        "label": "语域对话",
        "desc": "同一事件在朋友/室友与同事/主管之间的语域切换与回应。",
        "track": "drill",
    },
    "reading_cloze": {
        "id": "reading_cloze",
        "label": "语境阅读",
        "desc": "A2–B1 短阅读片段的指代衔接、语境填空与理解判断。",
        "track": "drill",
    },
    "translation": {
        "id": "translation",
        "label": "防直译汉译英",
        "desc": "绕开常见中式直译陷阱，选择最自然的英文表达。",
        "track": "drill",
    },
    "writing": {
        "id": "writing",
        "label": "交际写作",
        "desc": "带自然日常版与进阶凝练版两档范文的真实交际写作任务。",
        "track": "writing",
    },
}

_ENG_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")

# 各 Stage 0 单元默认推荐的综合题型组合（当 task_type="auto" 时使用）
_STAGE0_DEFAULT_TASK_FOCUS: dict[str, str] = {
    "0.1": "collocation",
    "0.2": "grammar_skeleton",
    "0.3": "grammar_skeleton",
    "0.4": "grammar_skeleton",
    "0.5": "grammar_skeleton",
    "0.6": "grammar_skeleton",
    "0.7": "dialogue_register",
    "0.8": "dialogue_register",
    "0.9": "dictation",
    "0.10": "reading_cloze",
    "0.exam": "mixed",
}

# ---------------------------------------------------------------------------
# Stage 0（0.1–0.10 + 0.exam）严格对齐单元主题的本地兜底题库
# 每单元包含：
#   choices: 3–4 道贴合本单元的精选选择题（覆盖搭配/骨架/语域/阅读/防直译）
#   dictations: 2 道贴合本单元语境与目标结构的听写句
#   writing: 1 个对齐本单元主题的写作任务（含自然日常版与进阶凝练版双范文）
#   warmup: 1 条与本单元高频错误对齐的改写热身
# ---------------------------------------------------------------------------

_STAGE0_LOCAL_BANK: dict[str, dict[str, Any]] = {
    "0.1": {
        "choices": [
            {
                "id": "e01_c1",
                "kind": "collocation",
                "prompt": "昨天雨下得很大，以下哪句英文最自然？",
                "options": [
                    "Yesterday it had a big rain all afternoon.",
                    "Yesterday there rained very big.",
                    "Yesterday it rained heavily all afternoon.",
                    "Yesterday the rain opened very strongly.",
                ],
                "answer": 2,
                "explanation": "英文不说 big rain 或 open the rain，表达“雨下得很大”常用 rain heavily / heavy rain。",
                "expression": {"phrase": "rain heavily", "note": "雨下得很大（避免 big rain）"},
                "tags": ["english.s0.collocation", "english.s0.l1_transfer", "collocation"],
            },
            {
                "id": "e01_c2",
                "kind": "collocation",
                "prompt": "请选出搭配最自然的一项：I need to ___ a quick decision before Friday.",
                "options": ["do", "make", "open", "take out"],
                "answer": 1,
                "explanation": "表达“做决定”固定用 make a decision，不能直译为 do a decision。",
                "expression": {"phrase": "make a decision", "note": "做决定（不用 do）"},
                "tags": ["english.s0.delexical_verbs", "english.s0.collocation", "collocation"],
            },
            {
                "id": "e01_c3",
                "kind": "translation",
                "prompt": "“天黑了，能帮我开一下灯吗？”哪句译法最地道？",
                "options": [
                    "Could you open the light for me?",
                    "Could you turn on the light for me?",
                    "Could you make the light open for me?",
                    "Could you take the light on for me?",
                ],
                "answer": 1,
                "explanation": "电器开关用 turn on / turn off，不能用中文直译的 open / close。",
                "expression": {"phrase": "turn on the light", "note": "开灯（避免 open the light）"},
                "tags": ["english.s0.l1_transfer", "english.s0.collocation", "translation"],
            },
            {
                "id": "e01_c4",
                "kind": "collocation",
                "prompt": "下列哪组动词与名词的搭配全部正确？",
                "options": [
                    "do a mistake / make homework / see a book",
                    "make a mistake / do homework / read a book",
                    "take a mistake / have homework / open a book TV",
                    "get a mistake / do a coffee / watch a book",
                ],
                "answer": 1,
                "explanation": "常见分工：make a mistake（犯错）、do homework（做作业）、read a book（看书）。",
                "expression": {"phrase": "do homework / make a mistake", "note": "make 与 do 的典型分工"},
                "tags": ["english.s0.delexical_verbs", "collocation"],
            },
        ],
        "dictations": [
            {
                "id": "e01_d1",
                "sentence": "Please turn off the light before you take a short break.",
                "hint_zh": "休息一小会儿前请把灯关掉。",
                "focus_words": ["turn off", "take", "break"],
                "expression": {"phrase": "take a short break", "note": "短暂休息"},
                "tags": ["english.s0.delexical_verbs", "english.s0.collocation", "dictation"],
            },
            {
                "id": "e01_d2",
                "sentence": "She made a quick note and got ready to do the dishes.",
                "hint_zh": "她飞快记了笔记，准备去洗碗。",
                "focus_words": ["made", "note", "do the dishes"],
                "expression": {"phrase": "do the dishes", "note": "洗碗"},
                "tags": ["english.s0.delexical_verbs", "english.s0.collocation", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_1",
            "title": "给朋友发消息说说你的工作日傍晚日常",
            "scenario_zh": "朋友问你平时的工作日傍晚怎么安排，请用自然英文介绍你做晚饭、做家务、短暂休息和睡前看书的习惯，避开 open the light、see a book、do a decision 等直译。",
            "source_excerpt": "Friend: What does your typical weekday evening look like? Mine always feels so rushed.",
            "prompt_en": "Reply in natural English describing your weekday evening routine using make / do / take / have / get accurately.",
            "required_points": [
                "至少准确使用 3 个高频轻动词搭配（make / do / take / have / get）",
                "描述 2–3 个连续的傍晚活动（如做饭、洗碗、休息、读书）",
                "避免 open the light、see a book、big rain 等逐字直译",
            ],
            "target_expressions": ["do the dishes", "take a break", "have dinner", "make a plan", "get home"],
            "natural_exemplar": "After I get home around six, I usually take a short break and have a glass of water. Then I make dinner and do the dishes right away so the kitchen stays clean. Before bed, I turn off the main light and read a book for twenty minutes to unwind.",
            "advanced_exemplar": "Most evenings follow a calm rhythm: once I get home at six, I take ten minutes to decompress before making dinner. I try to do the dishes immediately so nothing piles up. Around ten, I dim the desk lamp, make a simple plan for the next morning, and read a few chapters in bed.",
            "keywords": ["home", "dinner", "dishes", "break", "light", "read"],
        },
        "warmup": {
            "bad": "I opened the light, saw a book, and did a quick decision to sleep early.",
            "hint": "检查开灯、看书与做决定的动宾搭配",
            "ref": "I turned on the light, read a book, and made a quick decision to go to bed early.",
        },
    },
    "0.2": {
        "choices": [
            {
                "id": "e02_c1",
                "kind": "grammar_skeleton",
                "prompt": "We have a team review ___ 9:30 a.m. ___ Tuesday ___ the second floor.",
                "options": [
                    "in / at / on",
                    "at / on / on",
                    "on / in / at",
                    "at / in / at",
                ],
                "answer": 1,
                "explanation": "时刻点用 at（at 9:30 a.m.），具体某一天用 on（on Tuesday），楼层表面用 on（on the second floor）。",
                "expression": {"phrase": "on the second floor", "note": "楼层表面用介词 on"},
                "tags": ["english.s0.preposition", "english.s0.spatial_frame", "grammar_skeleton"],
            },
            {
                "id": "e02_c2",
                "kind": "grammar_skeleton",
                "prompt": "“请在周五下午五点之前把草稿发给我。”横线处应填：Please send me the draft ___ 5 p.m. Friday.",
                "options": ["until", "during", "by", "for"],
                "answer": 2,
                "explanation": "表达“最晚截止到某个时间点完成动作”用 by；until 表示持续状态一直延续到某时刻。",
                "expression": {"phrase": "by 5 p.m. Friday", "note": "截止时间用 by"},
                "tags": ["english.s0.time_boundary", "english.s0.preposition", "grammar_skeleton"],
            },
            {
                "id": "e02_c3",
                "kind": "reading_cloze",
                "prompt": "短句语境：I stayed at the library ___ three hours, and I fell asleep once ___ the quiet afternoon lecture.",
                "options": [
                    "during / for",
                    "for / during",
                    "until / by",
                    "by / for",
                ],
                "answer": 1,
                "explanation": "three hours 是持续时长，用 for；the quiet afternoon lecture 是事件窗口，用 during。",
                "expression": {"phrase": "for three hours / during the lecture", "note": "时长用 for，事件窗口用 during"},
                "tags": ["english.s0.time_boundary", "reading_cloze"],
            },
            {
                "id": "e02_c4",
                "kind": "translation",
                "prompt": "“店里一直营业到晚上九点。”以下哪句介词最准确？",
                "options": [
                    "The shop stays open by 9 p.m.",
                    "The shop stays open during 9 p.m.",
                    "The shop stays open until 9 p.m.",
                    "The shop stays open for 9 p.m.",
                ],
                "answer": 2,
                "explanation": "“营业状态持续到九点结束”是持续状态终点，必须用 until。",
                "expression": {"phrase": "stay open until 9 p.m.", "note": "状态持续至某时刻用 until"},
                "tags": ["english.s0.time_boundary", "translation"],
            },
        ],
        "dictations": [
            {
                "id": "e02_d1",
                "sentence": "Please finish the report by Friday and wait at the front desk.",
                "hint_zh": "请在周五前完成报告，并在前台等候。",
                "focus_words": ["by Friday", "at the front desk"],
                "expression": {"phrase": "by Friday", "note": "周五截止"},
                "tags": ["english.s0.preposition", "english.s0.time_boundary", "dictation"],
            },
            {
                "id": "e02_d2",
                "sentence": "She lived in Kyoto for two years and never traveled during August.",
                "hint_zh": "她在京都住了两年，而且从未在八月旅行。",
                "focus_words": ["in Kyoto", "for two years", "during August"],
                "expression": {"phrase": "for two years", "note": "持续两年"},
                "tags": ["english.s0.preposition", "english.s0.spatial_frame", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_2",
            "title": "给来访朋友写一份时间地点清楚的碰面路线",
            "scenario_zh": "朋友周六第一次来你的城市，请写一条清楚的英文说明：碰面时间与地点、你们计划待多久、什么时间前要出发，以及晚饭店营业到几点。",
            "source_excerpt": "Guest: I arrive at the main station on Saturday morning. Where and when should we meet?",
            "prompt_en": "Send clear meetup directions using in / on / at and at least two boundary prepositions (for / during / by / until).",
            "required_points": [
                "准确使用 in / on / at 标注城市/日期/具体时刻与地点",
                "至少准确使用 2 个时间边界介词（for / during / by / until）",
                "信息可直接照着执行，无歧义",
            ],
            "target_expressions": ["at the south gate", "on Saturday morning", "for an hour", "by 6 p.m.", "until 9 p.m."],
            "natural_exemplar": "Let's meet at the south gate of the station at 10 a.m. on Saturday. We can walk in the old park for an hour and grab lunch on the second floor of the mall. Please drop off your bag by 3 p.m. because the museum stays open only until 5 p.m.",
            "advanced_exemplar": "Wait for me at the south exit at 10 a.m. on Saturday, right beside the bakery on the ground floor. We'll stroll through the park for about an hour before heading indoors during the midday heat. If we check your bags at the hotel by 2:30, we'll still have a comfortable stretch before the gallery closes at 5, and our dinner spot stays open until 9:30.",
            "keywords": ["saturday", "station", "park", "hour", "until", "by"],
        },
        "warmup": {
            "bad": "Let's meet in 3 p.m. at Friday, and please reply me until tomorrow morning.",
            "hint": "检查时刻/星期介词，以及截止时间 by 与 reply to 的搭配",
            "ref": "Let's meet at 3 p.m. on Friday, and please reply to me by tomorrow morning.",
        },
    },
    "0.3": {
        "choices": [
            {
                "id": "e03_c1",
                "kind": "grammar_skeleton",
                "prompt": "“昨天公司开了一场很长的会。”哪句英文的主谓骨架最地道？",
                "options": [
                    "Yesterday had a very long meeting in our office.",
                    "There was a very long meeting in our office yesterday.",
                    "In our office yesterday had a long meeting.",
                    "Yesterday was a very long meeting had in our office.",
                ],
                "answer": 1,
                "explanation": "英文不能用“时间/地点 + have”作存在句，应使用 There be 句型，并补上过去时 was。",
                "expression": {"phrase": "There was a long meeting", "note": "用 There be 替代 Yesterday had..."},
                "tags": ["english.s0.dummy_subject", "english.s0.subject_verb", "grammar_skeleton"],
            },
            {
                "id": "e03_c2",
                "kind": "grammar_skeleton",
                "prompt": "下面哪句没有“逗号拼接（comma splice）”错误？",
                "options": [
                    "The train was delayed, I arrived ten minutes late.",
                    "It started to rain, we ran back inside quickly.",
                    "The train was delayed, so I arrived ten minutes late.",
                    "She finished her draft, she sent it to the editor.",
                ],
                "answer": 2,
                "explanation": "两个完整独立分句不能只靠逗号连接；需加并列连词（如 , so）、改用句号拆成两句，或用分号。",
                "expression": {"phrase": ", so + clause", "note": "用连词修复逗号拼接"},
                "tags": ["english.s0.punctuation_boundary", "grammar_skeleton"],
            },
            {
                "id": "e03_c3",
                "kind": "translation",
                "prompt": "“在雨天早起很难。”哪句形式主语结构正确？",
                "options": [
                    "On rainy days is very hard to get up early.",
                    "Very hard to get up early on rainy days.",
                    "It is very hard to get up early on rainy days.",
                    "There is very hard to get up early on rainy days.",
                ],
                "answer": 2,
                "explanation": "英文句子必须有显性主语，表达“做某事很难”应使用形式主语 It is + adj. + to do。",
                "expression": {"phrase": "It is hard to...", "note": "形式主语 It 支撑完整句"},
                "tags": ["english.s0.dummy_subject", "translation"],
            },
            {
                "id": "e03_c4",
                "kind": "grammar_skeleton",
                "prompt": "请把下面粘连句拆改得最准确：My phone died, I couldn't call you.",
                "options": [
                    "My phone died, couldn't call you.",
                    "Because my phone died, so I couldn't call you.",
                    "My phone died. I couldn't call you.",
                    "My phone died, that I couldn't call you.",
                ],
                "answer": 2,
                "explanation": "最利落的拆解法是用句号拆成两个各自有主语和限定动词的独立句，切忌同时堆上 because 与 so。",
                "expression": {"phrase": "Two clear sentences", "note": "一句一事，告别逗号拼接"},
                "tags": ["english.s0.punctuation_boundary", "english.s0.subject_verb", "grammar_skeleton"],
            },
        ],
        "dictations": [
            {
                "id": "e03_d1",
                "sentence": "There was heavy traffic this morning, so I took the subway.",
                "hint_zh": "今天早上交通很堵，所以我坐了地铁。",
                "focus_words": ["There was", "so", "took"],
                "expression": {"phrase": "There was heavy traffic", "note": "标准存在句 + , so 衔接"},
                "tags": ["english.s0.dummy_subject", "english.s0.punctuation_boundary", "dictation"],
            },
            {
                "id": "e03_d2",
                "sentence": "It is easy to forget small details. Always write them down.",
                "hint_zh": "小细节很容易忘，记得随时写下来。",
                "focus_words": ["It is easy", "details", "write them down"],
                "expression": {"phrase": "It is easy to...", "note": "形式主语句型"},
                "tags": ["english.s0.dummy_subject", "english.s0.punctuation_boundary", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_3",
            "title": "写一则通勤小插曲，确保零无主句、零逗号拼接",
            "scenario_zh": "记录一次你早晚通勤的小插曲（如地铁故障、突然下雨、忘了耳机），要求每句话主谓完整，正确使用 There be 或 It is，并彻底避免逗号拼接。",
            "source_excerpt": "Prompt: Write a short note about a small commute surprise without any comma splices.",
            "prompt_en": "Write a short paragraph about a commute hiccup using There be, dummy subject It, and clean sentence boundaries.",
            "required_points": [
                "至少使用 1 句 There be 句型与 1 句 It is ... to ... 形式主语句",
                "全文零逗号拼接（两个完整句之间用句号、分号或合适连词）",
                "每句都有明确主语与限定动词",
            ],
            "target_expressions": ["There was", "It was hard to", "so I decided to", "in the end"],
            "natural_exemplar": "There was a sudden storm yesterday evening. I forgot my umbrella, so I waited under the subway roof for ten minutes. It was hard to find a taxi during rush hour. In the end, I bought a cheap raincoat nearby and walked home slowly.",
            "advanced_exemplar": "Yesterday evening there was a sharp downpour just as I left the office. Because I had left my umbrella at home, I waited under the station awning for ten minutes. It proved nearly impossible to hail a cab during rush hour; in the end, I picked up a foldable poncho from a corner shop and walked the rest of the way.",
            "keywords": ["there", "storm", "wait", "taxi", "home", "subway"],
        },
        "warmup": {
            "bad": "Yesterday had no seats on the bus, very hard to stand for forty minutes.",
            "hint": "把 Yesterday had 改为 There were；补上形式主语 It was，并消除逗号拼接",
            "ref": "There were no seats on the bus yesterday. It was very hard to stand for forty minutes.",
        },
    },
    "0.4": {
        "choices": [
            {
                "id": "e04_c1",
                "kind": "grammar_skeleton",
                "prompt": "首次提及与再次回指：I bought ___ old chair at the market. ___ chair fits nicely beside my desk.",
                "options": [
                    "a / A",
                    "an / The",
                    "the / A",
                    "Ø / The",
                ],
                "answer": 1,
                "explanation": "首次引入单数可数名词，old 以元音音素 /oʊ/ 开头，用 an；第二次提及同一把椅子已属双方明确对象，改用 the。",
                "expression": {"phrase": "an old chair ... the chair", "note": "首次泛指 → 再次特指"},
                "tags": ["english.s0.article", "english.s0.reference_tracking", "grammar_skeleton"],
            },
            {
                "id": "e04_c2",
                "kind": "grammar_skeleton",
                "prompt": "下面哪句对不可数名词的使用完全正确？",
                "options": [
                    "Thank you for giving me an advice.",
                    "We moved many new furnitures into the flat.",
                    "Could you share some useful information with me?",
                    "I have two heavy luggages waiting downstairs.",
                ],
                "answer": 2,
                "explanation": "advice、furniture、information、luggage、news、knowledge 均为不可数名词，不能加 a/an 或 -s，常用 some / a piece of 修饰。",
                "expression": {"phrase": "some useful information", "note": "不可数名词搭配 some / a piece of"},
                "tags": ["english.s0.countability", "grammar_skeleton"],
            },
            {
                "id": "e04_c3",
                "kind": "reading_cloze",
                "prompt": "短阅读填空：I love ___ music when I cook, so I asked ___ neighbor to lend me a small speaker. Later, ___ speaker stopped working.",
                "options": [
                    "the / Ø / a",
                    "Ø / the / the",
                    "a / the / a",
                    "Ø / a / a",
                ],
                "answer": 1,
                "explanation": "泛指“音乐”这一不可数概念用零冠词（Ø）；双方明确的“那位邻居”用 the；前文刚提到的 speaker 再次回指用 the。",
                "expression": {"phrase": "love music (Ø)", "note": "泛指不可数或复数概念用零冠词"},
                "tags": ["english.s0.article", "english.s0.reference_tracking", "reading_cloze"],
            },
            {
                "id": "e04_c4",
                "kind": "translation",
                "prompt": "“她昨天给我带来了一个好消息。”哪句译法最准确？",
                "options": [
                    "She brought me a good news yesterday.",
                    "She brought me some good newses yesterday.",
                    "She brought me a piece of good news yesterday.",
                    "She brought me many good news yesterday.",
                ],
                "answer": 2,
                "explanation": "news 虽然以 s 结尾，但是不可数名词！不能说 a news 或 newses，要说 a piece of good news 或 some good news。",
                "expression": {"phrase": "a piece of good news", "note": "一条好消息（news 不可数）"},
                "tags": ["english.s0.countability", "translation"],
            },
        ],
        "dictations": [
            {
                "id": "e04_d1",
                "sentence": "She gave me a piece of advice about buying new furniture.",
                "hint_zh": "她给了我一条关于买新家具的建议。",
                "focus_words": ["a piece of advice", "new furniture"],
                "expression": {"phrase": "a piece of advice", "note": "一条建议（advice 不可数）"},
                "tags": ["english.s0.countability", "english.s0.article", "dictation"],
            },
            {
                "id": "e04_d2",
                "sentence": "I borrowed an umbrella from the teacher, and I returned the umbrella today.",
                "hint_zh": "我向老师借了一把伞，今天把那把伞还回去了。",
                "focus_words": ["an umbrella", "the teacher", "the umbrella"],
                "expression": {"phrase": "an ... the ...", "note": "冠词指代推进"},
                "tags": ["english.s0.article", "english.s0.reference_tracking", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_4",
            "title": "写一段搬家或整理房间小记（冠词追踪 + 不可数名词）",
            "scenario_zh": "写一段英文小记，记录你最近搬家或重新整理房间时添置了某件旧物/小物件、向朋友讨教了建议、搬了行李或家具，重点把 a/an → the 指代推进和不可数名词写准。",
            "source_excerpt": "Note: Track at least one item from first mention (a/an) to second mention (the), and keep uncountable nouns singular.",
            "prompt_en": "Write a short moving or room-tidying note demonstrating accurate a / an / the / zero-article choices and uncountable nouns.",
            "required_points": [
                "至少追踪一个物件从首次提及（a/an）到再次回指（the）",
                "准确使用至少 2 个不可数名词（advice / furniture / luggage / information / news），严禁加 -s",
                "单数可数名词不裸奔（不漏掉冠词或限定词）",
            ],
            "target_expressions": ["a piece of advice", "new furniture", "heavy luggage", "an old lamp", "the lamp"],
            "natural_exemplar": "Last weekend I moved my heavy luggage into a small studio. I bought an old lamp at a street shop, and the lamp makes the room feel warm. My sister also gave me some great advice about arranging the furniture. I really enjoyed the quiet afternoon there.",
            "advanced_exemplar": "Moving my luggage into the new studio took all Saturday morning, leaving me exhausted by noon. Fortunately, a close friend offered a piece of practical advice on arranging the furniture so sunlight reaches the desk. On the way home I spotted an old wooden lamp at a flea market, and once I plugged it in, the lamp transformed the entire corner.",
            "keywords": ["luggage", "furniture", "advice", "lamp", "room", "the"],
        },
        "warmup": {
            "bad": "I bought old desk and asked teacher for an advice about many furnitures.",
            "hint": "补上 an/the，并把 advice、furniture 改回不可数表达",
            "ref": "I bought an old desk and asked the teacher for some advice about the furniture.",
        },
    },
    "0.5": {
        "choices": [
            {
                "id": "e05_c1",
                "kind": "grammar_skeleton",
                "prompt": "“这把钥匙属于前台经理。”哪句英文正确？",
                "options": [
                    "This key is belonging to the manager.",
                    "This key belongs to the manager.",
                    "This key belongs the manager.",
                    "This key is belong to the manager.",
                ],
                "answer": 1,
                "explanation": "belong 是状态动词，一般不用进行时，且必须搭配介词 to（belong to sb.）。",
                "expression": {"phrase": "belong to", "note": "状态动词，不用进行时且须加 to"},
                "tags": ["english.s0.stative_verbs", "english.s0.present_contrast", "grammar_skeleton"],
            },
            {
                "id": "e05_c2",
                "kind": "grammar_skeleton",
                "prompt": "区分长期习惯与近期暂时安排：I usually ___ to work, but this week I ___ the subway.",
                "options": [
                    "am biking / take",
                    "bike / am taking",
                    "biking / take",
                    "bike / take",
                ],
                "answer": 1,
                "explanation": "usually 标志长期习惯，用一般现在时（bike）；this week 表示当前阶段的临时安排，用现在进行时（am taking）。",
                "expression": {"phrase": "usually do ... this week I'm doing", "note": "习惯 vs 近期临时状态"},
                "tags": ["english.s0.tense_aspect", "english.s0.present_contrast", "grammar_skeleton"],
            },
            {
                "id": "e05_c3",
                "kind": "reading_cloze",
                "prompt": "选择符合状态动词规则的句子：",
                "options": [
                    "I am knowing the answer, so don't worry.",
                    "She is preferring tea over coffee these days.",
                    "Do you understand what the sign means?",
                    "They are believing that the plan will work.",
                ],
                "answer": 2,
                "explanation": "know / prefer / believe / understand 属于心理状态动词，通常使用一般现在时而非进行时。",
                "expression": {"phrase": "Do you understand?", "note": "状态动词用一般现在时"},
                "tags": ["english.s0.stative_verbs", "reading_cloze"],
            },
            {
                "id": "e05_c4",
                "kind": "translation",
                "prompt": "“嘘，她此刻正在楼上跟客户开视频会议。”最准确的译法是：",
                "options": [
                    "Shh, she has a video call upstairs right now.",
                    "Shh, she is having a video call upstairs right now.",
                    "Shh, she having a video call upstairs right now.",
                    "Shh, she is have a video call upstairs right now.",
                ],
                "answer": 1,
                "explanation": "right now 强调说话此刻正在发生的动作，且此处 have 表示“进行（会议）”，是动作意义，须用现在进行时 is having。",
                "expression": {"phrase": "is having a video call", "note": "have 表动作时可用进行时"},
                "tags": ["english.s0.tense_aspect", "translation"],
            },
        ],
        "dictations": [
            {
                "id": "e05_d1",
                "sentence": "She usually drives to work, but she is walking this week.",
                "hint_zh": "她平时开车上班，但这周改走路上班了。",
                "focus_words": ["usually drives", "is walking", "this week"],
                "expression": {"phrase": "usually drives ... is walking", "note": "一般现在 vs 现在进行对比"},
                "tags": ["english.s0.present_contrast", "english.s0.tense_aspect", "dictation"],
            },
            {
                "id": "e05_d2",
                "sentence": "I understand your point, and this notebook belongs to our team.",
                "hint_zh": "我理解你的意思，这本笔记本属于我们团队。",
                "focus_words": ["understand", "belongs to"],
                "expression": {"phrase": "belongs to our team", "note": "状态动词 + 三单 -s + to"},
                "tags": ["english.s0.stative_verbs", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_5",
            "title": "写对比短段：平时的我 vs 这周临时的变化",
            "scenario_zh": "向新朋友介绍你平时稳定的日常习惯，以及这周因为天气、工作或生活调整正在做的临时改变，同时至少自然用到一个状态动词（如 know / prefer / belong to / understand）。",
            "source_excerpt": "Prompt: Compare your usual weekly routine with what you are doing differently this week.",
            "prompt_en": "Contrast your regular habits (present simple) with temporary changes this week (present continuous), and include at least one stative verb accurately.",
            "required_points": [
                "至少 2 句一般现在时描述长期习惯或事实",
                "至少 2 句现在进行时描述此刻或这周的临时安排",
                "正确使用至少 1 个状态动词（不加 -ing）",
            ],
            "target_expressions": ["usually", "this week", "right now", "prefer", "belong to"],
            "natural_exemplar": "I usually drink coffee every morning and work at my desk. However, this week I am staying at my parents' house, so I am working from the kitchen table instead. Right now I am writing with a pen that belongs to my dad. I actually prefer this quiet routine.",
            "advanced_exemplar": "Normally my weekdays run on autopilot: black coffee at eight, deep work in the office, and an evening jog by the river. This week is different because builders are repairing our floor, leaving me temporarily working from a sunlit café down the street. I know the noise picks up around noon, yet I really prefer the change of scenery for now.",
            "keywords": ["usually", "this week", "prefer", "working", "right now"],
        },
        "warmup": {
            "bad": "Right now I read a book, and I am knowing this bag is belong to Lucy.",
            "hint": "此刻动作用进行时；know 与 belong to 不能用进行时且注意三单",
            "ref": "Right now I am reading a book, and I know this bag belongs to Lucy.",
        },
    },
    "0.6": {
        "choices": [
            {
                "id": "e06_c1",
                "kind": "grammar_skeleton",
                "prompt": "已结束时间点 vs 延续至今：I ___ in this city since 2022, and I ___ my apartment two years ago.",
                "options": [
                    "lived / have rented",
                    "have lived / rented",
                    "live / rented",
                    "have lived / have rented",
                ],
                "answer": 1,
                "explanation": "since 2022 表示延续到现在，用现在完成时 have lived；two years ago 是明确的过去结束时间点，必须用一般过去时 rented。",
                "expression": {"phrase": "have lived since 2022", "note": "since 配现在完成时"},
                "tags": ["english.s0.present_perfect", "english.s0.past_timeline", "grammar_skeleton"],
            },
            {
                "id": "e06_c2",
                "kind": "grammar_skeleton",
                "prompt": "“她去过东京两次，目前人不在东京。”哪句正确？",
                "options": [
                    "She has gone to Tokyo twice.",
                    "She has been to Tokyo twice.",
                    "She went to Tokyo since twice.",
                    "She has been in Tokyo ago.",
                ],
                "answer": 1,
                "explanation": "have been to 表示“去过且已回来”的经历；have gone to 表示“去了还没回来”。",
                "expression": {"phrase": "have been to Tokyo", "note": "去过并已返回"},
                "tags": ["english.s0.present_perfect", "english.s0.irregular_verbs", "grammar_skeleton"],
            },
            {
                "id": "e06_c3",
                "kind": "reading_cloze",
                "prompt": "对话填空：Have you finished the slides ___? — Yes, I ___ them an hour ago.",
                "options": [
                    "already / have sent",
                    "yet / sent",
                    "since / send",
                    "ago / sent",
                ],
                "answer": 1,
                "explanation": "疑问句句尾询问“已经……了吗”用 yet；答句带明确过去时间 an hour ago，用一般过去时 sent。",
                "expression": {"phrase": "finished ... yet?", "note": "yet 用于完成时疑问/否定句"},
                "tags": ["english.s0.past_timeline", "english.s0.present_perfect", "reading_cloze"],
            },
            {
                "id": "e06_c4",
                "kind": "grammar_skeleton",
                "prompt": "下面哪组不规则动词的过去式与过去分词完全正确？",
                "options": [
                    "write – wrote – written / see – saw – seen",
                    "write – writed – written / buy – buyed – bought",
                    "go – went – goed / take – took – taked",
                    "speak – spoke – spoken / forget – forgot – forgetted",
                ],
                "answer": 0,
                "explanation": "高频不规则三态：write-wrote-written，see-saw-seen；其余选项均误加了 -ed。",
                "expression": {"phrase": "wrote / written", "note": "高频不规则动词三态"},
                "tags": ["english.s0.irregular_verbs", "grammar_skeleton"],
            },
        ],
        "dictations": [
            {
                "id": "e06_d1",
                "sentence": "I haven't seen him since Monday, but we spoke yesterday.",
                "hint_zh": "从周一起我就没见过他，不过我们昨天通过电话。",
                "focus_words": ["haven't seen", "since Monday", "spoke yesterday"],
                "expression": {"phrase": "haven't seen ... since", "note": "延续至今的否定完成时"},
                "tags": ["english.s0.present_perfect", "english.s0.irregular_verbs", "dictation"],
            },
            {
                "id": "e06_d2",
                "sentence": "She has already written three emails and sent them ten minutes ago.",
                "hint_zh": "她已经写好了三封邮件，并在十分钟前发出去了。",
                "focus_words": ["has already written", "sent", "ten minutes ago"],
                "expression": {"phrase": "has already written", "note": "不规则过去分词 written"},
                "tags": ["english.s0.irregular_verbs", "english.s0.past_timeline", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_6",
            "title": "写一段阶段回顾：过去做过的事 vs 坚持至今的变化",
            "scenario_zh": "写一段简短回顾，讲讲你最近培养的一个习惯或技能：什么时候开始的（一般过去时），以及从那以后至今坚持了多久、有哪些进展（现在完成时）。",
            "source_excerpt": "Prompt: Look back on a habit or skill you started recently and describe your progress so far.",
            "prompt_en": "Combine past simple (closed past points) and present perfect (since / for / already / yet) to share your progress.",
            "required_points": [
                "至少 2 句一般过去时交代具体起点或某次事件（带 ago / last month / yesterday）",
                "至少 2 句现在完成时交代持续至今的变化（带 since / for / already / yet）",
                "准确使用至少 2 个不规则动词的过去式或过去分词",
            ],
            "target_expressions": ["started last month", "have kept", "since then", "already", "not ... yet"],
            "natural_exemplar": "I started learning to cook three months ago. Before that, I rarely made my own meals. Since then, I have cooked dinner at home for twelve weeks and have already learned five easy recipes. I haven't tried baking bread yet, but I want to test it soon.",
            "advanced_exemplar": "Three months ago, I decided to cut back on takeout and cook my own dinners. Those first attempts were clumsy, and I burned more than one pan. Still, I have stuck with the habit ever since, and I have already mastered half a dozen quick weeknight dishes. I haven't tackled sourdough yet, though I bought a mixing bowl last weekend.",
            "keywords": ["ago", "since", "already", "yet", "have", "started"],
        },
        "warmup": {
            "bad": "I have bought this bike two months ago, and I rode it every day since then.",
            "hint": "ago 配一般过去时；since then 配现在完成时",
            "ref": "I bought this bike two months ago, and I have ridden it every day since then.",
        },
    },
    "0.7": {
        "choices": [
            {
                "id": "e07_c1",
                "kind": "dialogue_register",
                "prompt": "刚听到敲门声，你临时决定去开门，用哪种将来表达最自然？",
                "options": [
                    "I am going to get it.",
                    "I'll get it.",
                    "I get it yesterday.",
                    "I must getting it.",
                ],
                "answer": 1,
                "explanation": "说话当下才做出的临时决定用 will（常缩略为 I'll）；be going to 用于早已形成的打算或有迹象的预测。",
                "expression": {"phrase": "I'll get it.", "note": "临时决定用 will"},
                "tags": ["english.s0.future_forms", "dialogue_register"],
            },
            {
                "id": "e07_c2",
                "kind": "grammar_skeleton",
                "prompt": "“明天的会议不必带纸质稿，但你必须准时到。”哪句情态动词准确？",
                "options": [
                    "You mustn't bring paper copies, but you should late.",
                    "You don't have to bring paper copies, but you must arrive on time.",
                    "You can't bring paper copies, and you don't have to arrive on time.",
                    "You mustn't arrive on time, but you have to bring paper copies.",
                ],
                "answer": 1,
                "explanation": "“不必”是 don't have to；mustn't 意为“严禁/绝不能”。语义差别非常大。",
                "expression": {"phrase": "don't have to vs mustn't", "note": "“不必” ≠ “严禁”"},
                "tags": ["english.s0.modals_nuance", "english.s0.obligation_choice", "grammar_skeleton"],
            },
            {
                "id": "e07_c3",
                "kind": "reading_cloze",
                "prompt": "已购票且时间确定的安排：We ___ to Hangzhou at 8:00 tomorrow morning—our train tickets are ready.",
                "options": [
                    "will leaving",
                    "are leaving",
                    "must leaving",
                    "have left tomorrow",
                ],
                "answer": 1,
                "explanation": "已经敲定并落实的近期日程（买好票/约好时间），最自然地使用现在进行时表将来安排。",
                "expression": {"phrase": "are leaving at 8:00 tomorrow", "note": "确定安排用现在进行时"},
                "tags": ["english.s0.future_forms", "reading_cloze"],
            },
            {
                "id": "e07_c4",
                "kind": "dialogue_register",
                "prompt": "向同事委婉提建议时，以下哪句最得体？",
                "options": [
                    "You must send this email right now!",
                    "You maybe should checking the file.",
                    "Could we double-check the numbers before sending it?",
                    "You have to listen to me on this.",
                ],
                "answer": 2,
                "explanation": "could we...? 语气柔和、协作感强，适合在职场中提出核对建议，避免生硬命令感。",
                "expression": {"phrase": "Could we double-check...?", "note": "礼貌委婉提议"},
                "tags": ["english.s0.modals_nuance", "dialogue_register"],
            },
        ],
        "dictations": [
            {
                "id": "e07_d1",
                "sentence": "You don't have to print the file, but you should read it tonight.",
                "hint_zh": "你不必打印这份文件，但今晚应该读一下。",
                "focus_words": ["don't have to", "should read"],
                "expression": {"phrase": "don't have to", "note": "不必做某事"},
                "tags": ["english.s0.obligation_choice", "english.s0.modals_nuance", "dictation"],
            },
            {
                "id": "e07_d2",
                "sentence": "I'm going to leave early, and I'll text you when I arrive.",
                "hint_zh": "我打算早点出发，到了之后会给你发消息。",
                "focus_words": ["I'm going to", "I'll text you"],
                "expression": {"phrase": "I'm going to ... I'll ...", "note": "事先计划 vs 顺手承诺"},
                "tags": ["english.s0.future_forms", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_7",
            "title": "写一条活动行前提醒（计划安排 + 规则边界）",
            "scenario_zh": "你正在组织一次周六小型读书会/徒步，请给参加者发一条行前提醒：交代已敲定的集合安排、你的临时协助承诺、哪些东西不必带，以及必须遵守的安全规则。",
            "source_excerpt": "Member: What should I prepare for Saturday's meetup? Do I need to bring printed notes?",
            "prompt_en": "Send a clear reminder distinguishing scheduled plans, spontaneous offers, optional items (don't have to), and required rules (must / have to).",
            "required_points": [
                "准确区分 will（临时决定/承诺）与 be going to / 现在进行时（确定计划）",
                "清楚使用 don't have to 表示“不必”，以及 should / must 表示建议或规则",
                "结构清晰，方便参加者直接照做",
            ],
            "target_expressions": ["we're meeting", "I'll bring", "don't have to", "should wear", "must stay"],
            "natural_exemplar": "We're meeting at the park gate at 9 a.m. on Saturday. I'm going to print a short map for everyone, and I'll bring extra water if it gets warm. You don't have to bring printed notes, just your favorite book. Please wear comfortable shoes, and we must leave the area tidy before heading home.",
            "advanced_exemplar": "Just a quick reminder: we're meeting at the north entrance at 9 a.m. on Saturday, rain or shine. I'm going to share the reading list beforehand, and if anyone runs late, text me and I'll wait by the café for ten minutes. You don't have to bring paper copies—a phone is plenty—though you should pack a light jacket. One small rule: we must keep our voices low once we enter the quiet lawn.",
            "keywords": ["saturday", "meeting", "don't have to", "should", "must", "will"],
        },
        "warmup": {
            "bad": "You mustn't bring a jacket if you feel warm, and I am going to answer the phone now.",
            "hint": "“不必”是 don't have to；当下临时决定去接电话用 I'll",
            "ref": "You don't have to bring a jacket if you feel warm, and I'll answer the phone now.",
        },
    },
    "0.8": {
        "choices": [
            {
                "id": "e08_c1",
                "kind": "dialogue_register",
                "prompt": "发给项目经理的改期消息，哪一条最符合职场得体语域且信息无歧义？",
                "options": [
                    "Hey boss, can't make it today, let's meet next week maybe.",
                    "I am afraid I must reject today's meeting forever.",
                    "Could we move today's check-in to Thursday at 2 p.m. or Friday at 10 a.m.? I need to finish the client fix first.",
                    "Sorry I am very busy, you wait for my message later.",
                ],
                "answer": 2,
                "explanation": "职场改期四步闭环：礼貌提议、简洁理由、给出 1–2 个具体可拍板的替代时段，方便对方直接确认。",
                "expression": {"phrase": "Could we move ... to ...?", "note": "职场明确改期请求"},
                "tags": ["english.s0.refusal_reschedule", "english.s0.register_shift", "dialogue_register"],
            },
            {
                "id": "e08_c2",
                "kind": "dialogue_register",
                "prompt": "发给室友提醒关灯，哪句既自然又没有翻译腔？",
                "options": [
                    "Dear roommate, I kindly request that you close the kitchen light.",
                    "Hey, could you turn off the kitchen light when you're done? Thanks!",
                    "You must open the dark in the kitchen now.",
                    "I am writing to inform you regarding the light situation.",
                ],
                "answer": 1,
                "explanation": "对室友无需公文套话，用轻松直接的口语请求，并确保搭配准确（turn off the light 而非 close the light）。",
                "expression": {"phrase": "when you're done", "note": "等你弄完后（自然口语）"},
                "tags": ["english.s0.register_shift", "english.s0.pragmatic_request", "dialogue_register"],
            },
            {
                "id": "e08_c3",
                "kind": "translation",
                "prompt": "委婉拒绝同事今晚加急请求并给出替代方案，哪句最得体？",
                "options": [
                    "No, I don't want to do it tonight.",
                    "I can't help you tonight because I am tired, sorry.",
                    "I'm tied up this evening, so I won't be able to review it tonight. Would tomorrow before noon work?",
                    "Maybe next time when I have good mood.",
                ],
                "answer": 2,
                "explanation": "委婉拒绝的关键是“简洁说明受限 + 给出可落地的替代时间”，不生硬也不过度道歉。",
                "expression": {"phrase": "I'm tied up this evening", "note": "今晚实在抽不开身"},
                "tags": ["english.s0.refusal_reschedule", "translation"],
            },
            {
                "id": "e08_c4",
                "kind": "reading_cloze",
                "prompt": "请补全对主管确认时间的结尾：Thanks for adjusting the schedule. I'll send the updated agenda ___.",
                "options": [
                    "some time later maybe",
                    "by 4 p.m. today",
                    "when I remember",
                    "next next day",
                ],
                "answer": 1,
                "explanation": "确认沟通闭环要给出明确可执行的时间节点（by 4 p.m. today），避免含糊拖延。",
                "expression": {"phrase": "by 4 p.m. today", "note": "明确承诺交付时间"},
                "tags": ["english.s0.pragmatic_request", "reading_cloze"],
            },
        ],
        "dictations": [
            {
                "id": "e08_d1",
                "sentence": "I'm tied up today, so could we move our call to Thursday at two?",
                "hint_zh": "我今天实在抽不开身，能把电话改到周四两点吗？",
                "focus_words": ["tied up", "move our call", "Thursday at two"],
                "expression": {"phrase": "move our call to...", "note": "把通话改期至……"},
                "tags": ["english.s0.refusal_reschedule", "english.s0.register_shift", "dictation"],
            },
            {
                "id": "e08_d2",
                "sentence": "Hey, would you mind turning down the music after ten tonight?",
                "hint_zh": "嘿，今晚十点以后能麻烦把音乐调小点吗？",
                "focus_words": ["would you mind", "turning down"],
                "expression": {"phrase": "would you mind -ing", "note": "礼貌请求对方做某事"},
                "tags": ["english.s0.pragmatic_request", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_8",
            "title": "同一件事双语域改期：发给好友 vs 发给项目经理",
            "scenario_zh": "周三晚上临时要陪家人去医院/处理急事，请针对同一件事写两条短消息：一条发给约好一起吃晚饭的好友 Leo，一条发给约好周三下午评审的项目经理 Clara。两条都要礼貌、理由清楚并给出具体替代时间。",
            "source_excerpt": "Situation: An urgent family errand came up on Wednesday afternoon and evening.",
            "prompt_en": "Write two short messages (to a close friend and to your manager) handling the reschedule with appropriate register and concrete alternative times.",
            "required_points": [
                "明显区分朋友口语语域与经理职场语域",
                "每条都包含：简洁理由 + 明确替代时段",
                "拒绝/改期不生硬、不模糊，方便对方立刻拍板",
            ],
            "target_expressions": ["something came up", "push ... back", "tied up", "would ... work for you", "rain check"],
            "natural_exemplar": "To Leo: Hey Leo, so sorry—something urgent came up with my family tomorrow night. Can we take a rain check and grab dinner on Friday at 7 instead?\n\nTo Clara: Hi Clara, I need to step out early on Wednesday for an urgent family matter. Could we move our review to Thursday at 2 p.m. or Friday morning at 10? Thank you for understanding.",
            "advanced_exemplar": "To Leo: Leo, I hate to bail, but an urgent family errand just popped up for Wednesday evening. Any chance we could push dinner to Friday at 7? First round's on me.\n\nTo Clara: Hi Clara, an unexpected family matter requires me to leave early on Wednesday. Would it be possible to reschedule our review to Thursday at 2 p.m. or Friday at 10 a.m.? I'll share the prep notes by noon tomorrow either way.",
            "keywords": ["wednesday", "thursday", "friday", "family", "move", "dinner"],
        },
        "warmup": {
            "bad": "Sorry I cannot come tomorrow meeting, let's do next week when free.",
            "hint": "改成礼貌职场语气，给出简洁理由和两个具体可确认时间",
            "ref": "I'm sorry I can't make tomorrow's meeting due to a conflict. Could we move it to Thursday at 2 p.m. or Friday at 10 a.m.?",
        },
    },
    "0.9": {
        "choices": [
            {
                "id": "e09_c1",
                "kind": "dictation",
                "prompt": "自然语速下容易混淆 /oʊ/ 与 /ɑː/：听到“She ___ need the extra copies.”（后面紧跟原形动词 need），横线处最可能是？",
                "options": ["want", "won't", "want to", "went"],
                "answer": 1,
                "explanation": "want 后面通常要接 to（want to need 语法不通）；won't 后直接接动词原形，说明此处是缩略词 won't。",
                "expression": {"phrase": "won't need", "note": "靠后续动词原形判定 won't vs want"},
                "tags": ["english.s0.contractions_listen", "english.s0.stress_weak_form", "dictation"],
            },
            {
                "id": "e09_c2",
                "kind": "dictation",
                "prompt": "在快速口语里功能词 of / for / the 常弱读。下列哪句把容易漏听的虚词与词尾全部补齐了？",
                "options": [
                    "Here is list book for tomorrow meeting.",
                    "Here's the list of books for tomorrow's meeting.",
                    "Here list of book tomorrow meeting.",
                    "Here's list of books for tomorrow meeting.",
                ],
                "answer": 1,
                "explanation": "注意缩略 Here's、定冠词 the、弱读介词 of/for，以及复数 books 与所有格 tomorrow's 的 -s 词尾。",
                "expression": {"phrase": "the list of books", "note": "弱读功能词与复数词尾"},
                "tags": ["english.s0.stress_weak_form", "english.s0.inflection_endings", "dictation"],
            },
            {
                "id": "e09_c3",
                "kind": "grammar_skeleton",
                "prompt": "根据时间线索补全 -ed 词尾：Last week we ___ two small mistakes and ___ them quickly.",
                "options": [
                    "notice / fix",
                    "noticed / fixed",
                    "notices / fixes",
                    "have notice / fixed",
                ],
                "answer": 1,
                "explanation": "在连读中 /t/、/d/ 词尾容易听不清，必须结合句首 Last week 的过去时间线索补齐 -ed。",
                "expression": {"phrase": "noticed / fixed", "note": "靠时间词还原 -ed 词尾"},
                "tags": ["english.s0.inflection_endings", "grammar_skeleton"],
            },
            {
                "id": "e09_c4",
                "kind": "dictation",
                "prompt": "哪句中缩略词 'd 的还原完全正确？“I'd rather wait until five.”",
                "options": [
                    "I had rather wait until five.",
                    "I would rather wait until five.",
                    "I did rather wait until five.",
                    "I could rather wait until five.",
                ],
                "answer": 1,
                "explanation": "'d + rather / like / prefer 时还原为 would；'d + 过去分词时还原为 had。",
                "expression": {"phrase": "I'd rather (= I would rather)", "note": "按后接词判断 'd 是 would 还是 had"},
                "tags": ["english.s0.contractions_listen", "dictation"],
            },
        ],
        "dictations": [
            {
                "id": "e09_d1",
                "sentence": "She won't need the extra copies of the notes for tomorrow.",
                "hint_zh": "她明天不需要那些额外的笔记副本了。",
                "focus_words": ["won't", "copies", "of the", "for"],
                "expression": {"phrase": "extra copies of the notes", "note": "弱读虚词与复数词尾"},
                "tags": ["english.s0.stress_weak_form", "english.s0.contractions_listen", "english.s0.inflection_endings", "dictation"],
            },
            {
                "id": "e09_d2",
                "sentence": "We've already noticed the issue, and I'd like to fix it before lunch.",
                "hint_zh": "我们已经注意到这个问题了，我想在午饭前把它修好。",
                "focus_words": ["We've", "noticed", "I'd like"],
                "expression": {"phrase": "We've already noticed", "note": "缩略 've + 过去分词 -ed"},
                "tags": ["english.s0.contractions_listen", "english.s0.inflection_endings", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_9",
            "title": "听写复盘笔记：写出弱读、缩略与词尾自检小段",
            "scenario_zh": "假装你在给同伴发一条语音转写校对说明：交代你刚才听写时漏掉了哪两个弱读虚词或缩略形式（如 won't / 've / didn't / of / for），并写出完整准确的原句与下次自检办法。",
            "source_excerpt": "Checklist: stress content words, restore weak function words (to/of/for), and verify -ed/-s endings by grammar clues.",
            "prompt_en": "Write a brief reflection note summarizing two weak-form, contraction, or ending errors you watched for and at least one fully corrected sentence.",
            "required_points": [
                "至少准确使用 2 个常见缩略词（如 won't / didn't / 've / 'd）",
                "至少包含 1 个带 -ed 或 -s 词尾线索的完整示范句",
                "说明一条靠语法线索防漏听的实用规则",
            ],
            "target_expressions": ["won't need", "didn't notice", "I'd like to", "list of", "endings"],
            "natural_exemplar": "When I checked my notes, I realized I missed two small clues. First, I heard want instead of won't, even though the next word was need. Second, I dropped the past ending on noticed. Next time, I'll check the time clue first and make sure weak words like of and for stay in place.",
            "advanced_exemplar": "Reviewing today's dictation showed how fast speech hides grammar clues. I originally wrote want instead of won't, forgetting that won't goes straight before a base verb like need. I'd also dropped the -ed ending on noticed and skipped the weak of in 'a list of books'. Next time, I'll pause after writing and verify every contraction and verb ending against context.",
            "keywords": ["won't", "noticed", "for", "of", "check", "ending"],
        },
        "warmup": {
            "bad": "Last week she want need extra copy of note for meeting.",
            "hint": "检查缩略 won't、复数 copies/notes 与弱读冠词 the",
            "ref": "Last week she didn't need the extra copies of the notes for the meeting.",
        },
    },
    "0.10": {
        "choices": [
            {
                "id": "e10_c1",
                "kind": "grammar_skeleton",
                "prompt": "消除双连词冗余：下面哪句英文的转折结构完全正确？",
                "options": [
                    "Although the café was crowded, but we found a quiet corner.",
                    "Although the café was crowded, we found a quiet corner.",
                    "Because it was raining, so we stayed indoors.",
                    "Though he was tired, however he still finished.",
                ],
                "answer": 1,
                "explanation": "英文中 although 与 but、because 与 so 绝不能同时成对出现，保留其一即可。",
                "expression": {"phrase": "Although ..., we ...", "note": "单轨逻辑，不用 although...but"},
                "tags": ["english.s0.causal_contrast", "grammar_skeleton"],
            },
            {
                "id": "e10_c2",
                "kind": "reading_cloze",
                "prompt": "消除指代歧义：My brother put the mug beside the laptop, and ___ fell off the desk. 若要让读者立刻明白是杯子掉了，怎么改最清楚？",
                "options": [
                    "keep 'it' and add a comma",
                    "replace 'it' with 'the mug'",
                    "replace 'it' with 'they'",
                    "delete the subject completely",
                ],
                "answer": 1,
                "explanation": "前句出现两个单数名词（mug 和 laptop），再用 it 会指代不清；直接重复具体名词 the mug 最清晰。",
                "expression": {"phrase": "the mug (clear reference)", "note": "双名词时避免模糊的 it"},
                "tags": ["english.s0.pronoun_reference", "reading_cloze"],
            },
            {
                "id": "e10_c3",
                "kind": "reading_cloze",
                "prompt": "按时间顺序选择最佳衔接词：___, I outlined the main points. ___, I drafted each paragraph. ___, I read it aloud to check the flow.",
                "options": [
                    "Finally / First / Then",
                    "First / Then / Finally",
                    "Because / So / Although",
                    "However / But / First",
                ],
                "answer": 1,
                "explanation": "清晰的顺序链（First → Then → Finally）能立刻帮读者跟上步骤推进。",
                "expression": {"phrase": "First ... Then ... Finally ...", "note": "时间顺序衔接链"},
                "tags": ["english.s0.sequence_cohesion", "reading_cloze"],
            },
            {
                "id": "e10_c4",
                "kind": "translation",
                "prompt": "“因为系统突然更新，所以我晚了十分钟才登录。”哪句最自然？",
                "options": [
                    "Because the system updated suddenly, so I logged in ten minutes late.",
                    "The system updated suddenly, because I logged in ten minutes late.",
                    "Because the system updated suddenly, I logged in ten minutes late.",
                    "Although the system updated suddenly, so I logged in late.",
                ],
                "answer": 2,
                "explanation": "因果句只需保留 because 或 so 中的一个；不能把两个连词同时套进同一句。",
                "expression": {"phrase": "Because ..., I ...", "note": "避免 because...so"},
                "tags": ["english.s0.causal_contrast", "translation"],
            },
        ],
        "dictations": [
            {
                "id": "e10_d1",
                "sentence": "Although it was raining, we walked to the station and caught the train.",
                "hint_zh": "虽然下着雨，我们还是走到车站赶上了火车。",
                "focus_words": ["Although", "walked", "caught"],
                "expression": {"phrase": "Although ..., we ...", "note": "单轨让步结构"},
                "tags": ["english.s0.causal_contrast", "dictation"],
            },
            {
                "id": "e10_d2",
                "sentence": "First I backed up the files. Then I restarted the laptop cleanly.",
                "hint_zh": "我先备份了文件，然后干净地重启了笔记本电脑。",
                "focus_words": ["First", "backed up", "Then", "restarted"],
                "expression": {"phrase": "First ... Then ...", "note": "顺序衔接推进"},
                "tags": ["english.s0.sequence_cohesion", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_10",
            "title": "写一段逻辑连贯的三步小故事（顺序 + 因果 + 转折）",
            "scenario_zh": "用 4–5 句英文记录一次你解决日常小故障的过程（例如 Wi-Fi 断线、耳机没电或忘带钥匙）：按顺序交代步骤，用准因果和转折连词，并确保所有代词 it / they / this 指代清楚。",
            "source_excerpt": "Prompt: Explain how you solved a small everyday glitch using sequence, cause/contrast, and unambiguous pronouns.",
            "prompt_en": "Write a cohesive mini-paragraph using First/Then/Finally, single-track causal/contrast connectors (no because...so or although...but), and clear noun/pronoun reference.",
            "required_points": [
                "至少使用 1 组顺序衔接词（First / Then / Finally）",
                "包含因果与转折各 1 处，且无 because...so 或 although...but 冗余",
                "所有代词 it / they / this 指代对象唯一且清楚",
            ],
            "target_expressions": ["First", "Then", "Finally", "Although", "because"],
            "natural_exemplar": "Yesterday my headphones stopped pairing right before a call. First, I turned Bluetooth off and back on, but the sound still cut out. Although I felt nervous, I stayed calm and checked the battery case. Because the left earbud was loose, it was not charging properly. Finally, I wiped the tiny metal pin and reconnected the headphones on time.",
            "advanced_exemplar": "Five minutes before a client call, my wireless headphones refused to connect. First, I toggled Bluetooth off and back on, yet the laptop still detected nothing. Although I was tempted to panic, I checked the charging case instead. Because the left earbud had shifted slightly, the battery had drained overnight. Finally, I switched to wired earbuds and joined the call right on schedule.",
            "keywords": ["first", "then", "finally", "although", "because", "headphones"],
        },
        "warmup": {
            "bad": "Because my laptop froze, so I clicked the mouse, although it was slow but it worked.",
            "hint": "删掉冗余的 so 与 but，并让 it 的指代更清楚",
            "ref": "Because my laptop froze, I restarted it. Although the reboot was slow, the system worked smoothly afterward.",
        },
    },
    "0.exam": {
        "choices": [
            {
                "id": "eex_c1",
                "kind": "grammar_skeleton",
                "prompt": "综合时态辨析：I ___ in Shanghai since 2021, and last month I ___ a new studio near the park.",
                "options": [
                    "lived / have rented",
                    "have lived / rented",
                    "am living / rent",
                    "have lived / have rented",
                ],
                "answer": 1,
                "explanation": "since 2021 用现在完成时，last month 用一般过去时，两条时间轴分工明确。",
                "expression": {"phrase": "have lived since ... / rented last month", "note": "完成时与过去时对照"},
                "tags": ["english.s0.past_timeline", "english.s0.present_perfect", "grammar_skeleton"],
            },
            {
                "id": "eex_c2",
                "kind": "dialogue_register",
                "prompt": "给主管发改期邮件且不失礼貌，哪句最合适？",
                "options": [
                    "Can't come today, wait next week.",
                    "I'm afraid I must leave for a family errand today. Could we move our check-in to Thursday at 3 p.m.?",
                    "Although I am busy today, but I will not join.",
                    "You don't have to wait me today, bye.",
                ],
                "answer": 1,
                "explanation": "同时达标：礼貌语域 + 具体理由 + 明确替代时段，且无冗余连词。",
                "expression": {"phrase": "Could we move ... to Thursday at 3 p.m.?", "note": "得体改期闭环"},
                "tags": ["english.s0.pragmatic_request", "english.s0.refusal_reschedule", "dialogue_register"],
            },
            {
                "id": "eex_c3",
                "kind": "grammar_skeleton",
                "prompt": "情态与冠词综合：You ___ bring ___ heavy luggage tomorrow; the hotel already provides basic supplies.",
                "options": [
                    "mustn't / a",
                    "don't have to / Ø",
                    "mustn't / many",
                    "shouldn't / an",
                ],
                "answer": 1,
                "explanation": "“不必”用 don't have to；luggage 是不可数名词，泛指时不加冠词（Ø）也不加 -s。",
                "expression": {"phrase": "don't have to bring heavy luggage", "note": "情态边界 + 不可数名词"},
                "tags": ["english.s0.obligation_choice", "english.s0.countability", "grammar_skeleton"],
            },
            {
                "id": "eex_c4",
                "kind": "translation",
                "prompt": "“虽然昨晚雨很大，但我们还是准时赶到了。”无中式腔的译法是：",
                "options": [
                    "Although yesterday had big rain, but we arrived on time.",
                    "Although it rained heavily last night, we still arrived on time.",
                    "Because it rained big yesterday, so we arrived on time.",
                    "It rained heavily, we still arrived on time.",
                ],
                "answer": 1,
                "explanation": "一题综合避开：Yesterday had、big rain、although...but 以及逗号拼接四大高频雷区。",
                "expression": {"phrase": "Although it rained heavily, we still...", "note": "综合去中式表达"},
                "tags": ["english.s0.causal_contrast", "english.s0.l1_transfer", "translation"],
            },
        ],
        "dictations": [
            {
                "id": "eex_d1",
                "sentence": "I've already sent the notes, so you won't need to print them again.",
                "hint_zh": "我已经把笔记发出去了，所以你不必再打印一遍了。",
                "focus_words": ["I've", "already sent", "won't need"],
                "expression": {"phrase": "won't need to", "note": "缩略词与弱读连贯听写"},
                "tags": ["english.s0.stress_weak_form", "english.s0.contractions_listen", "dictation"],
            },
            {
                "id": "eex_d2",
                "sentence": "Although we noticed a delay, there was still time to catch the train.",
                "hint_zh": "虽然我们注意到了延误，但还是有时间赶上火车。",
                "focus_words": ["Although", "noticed", "there was"],
                "expression": {"phrase": "there was still time", "note": "存在句 + 让步连贯 + -ed 词尾"},
                "tags": ["english.s0.causal_contrast", "english.s0.inflection_endings", "dictation"],
            },
        ],
        "writing": {
            "task_id": "ew_v2_0_exam",
            "title": "Stage 0 综合验收：给同事的一封简短改期与进度说明",
            "scenario_zh": "综合运用本阶段全部核心能力：说明你已完成的准备（现在完成/一般过去）、临时需要改期的原因与新时段（语域/将来/情态），并给对方一条清楚的无需准备事项（don't have to + 不可数名词/衔接词）。",
            "source_excerpt": "Stage 0 Mini KET→PET Checkpoint: Combine timeline control, polite rescheduling, clean punctuation, and paragraph cohesion.",
            "prompt_en": "Write a concise workplace message (45+ words) reporting progress, proposing a concrete reschedule time, and stating what the colleague does not need to prepare.",
            "required_points": [
                "同时包含已完成事项（过去/完成时）与未来改期安排（具体时段）",
                "语气得体、零逗号拼接、零 because...so / although...but 冗余",
                "至少准确使用 1 个情态动词边界（如 don't have to / could）与 1 个高频搭配",
            ],
            "target_expressions": ["have already", "Could we move", "don't have to", "take a look", "by Friday"],
            "natural_exemplar": "Hi Clara, I have already finished the first draft and sent you a copy this morning. However, an urgent errand came up this afternoon, so could we move our review to Thursday at 2 p.m.? You don't have to prepare extra slides—just take a look at the short notes before we talk. Although the schedule shifted, we will still finish everything by Friday.",
            "advanced_exemplar": "Hi Clara, I've finished the first draft and shared the file with you earlier today. Because an urgent issue came up this afternoon, could we push our check-in to Thursday at 2 p.m. or Friday at 10 a.m.? You don't have to bring printed feedback; I'll walk through the key changes directly. Although the timing shifted slightly, we're still comfortably on track to wrap up by Friday.",
            "keywords": ["already", "move", "thursday", "don't have to", "although", "friday"],
        },
        "warmup": {
            "bad": "Although I have finished the draft yesterday, but I cannot come today meeting, maybe next week.",
            "hint": "去掉冗余 but，修复完成时与 yesterday 的冲突，并给出明确改期时间",
            "ref": "I finished the draft yesterday, but I can't make today's meeting. Could we move it to Thursday at 2 p.m.?",
        },
    },
}

# ---------------------------------------------------------------------------
# 内部辅助函数
# ---------------------------------------------------------------------------


def _normalize_task_type(task_type: str | None, unit_id: str) -> str:
    """归一化练习形态，auto 时按单元主题选择最匹配形态。"""
    key = str(task_type or "auto").strip().lower()
    if key in ENG_TASK_TYPES:
        return key
    if key in ("auto", "default", "drill", "mixed", ""):
        return _STAGE0_DEFAULT_TASK_FOCUS.get(unit_id, "collocation")
    if key in ("grammar", "skeleton", "article", "preposition", "tense"):
        return "grammar_skeleton"
    if key in ("dialogue", "register", "pragmatic", "roleplay"):
        return "dialogue_register"
    if key in ("reading", "cloze"):
        return "reading_cloze"
    if key in ("translate", "zh_en", "l1"):
        return "translation"
    if key in ("listen", "listening"):
        return "dictation"
    if key in ("essay", "write"):
        return "writing"
    return _STAGE0_DEFAULT_TASK_FOCUS.get(unit_id, "collocation")


def _format_choice_item(item: dict[str, Any], *, source: str = "local", already_done: bool = False) -> dict[str, Any]:
    """统一格式化选择题，兼容 grade_english_drill_session 与新版 UI。"""
    kind = str(item.get("kind") or "collocation").strip()
    return {
        "id": str(item.get("id") or f"eng_c_{uuid.uuid4().hex[:8]}"),
        "qtype": "choice",
        "type": kind,
        "kind": kind,
        "prompt": str(item.get("prompt") or "").strip(),
        "options": [str(o).strip() for o in (item.get("options") or [])],
        "answer": int(item.get("answer", -1)),
        "explanation": str(item.get("explanation") or "").strip(),
        "expression": copy.deepcopy(item.get("expression")) if isinstance(item.get("expression"), dict) else None,
        "tags": [str(t) for t in (item.get("tags") or []) if t],
        "source": source,
        "already_done": bool(already_done),
    }


def _format_dictation_item(item: dict[str, Any], *, source: str = "local", already_done: bool = False) -> dict[str, Any]:
    """统一格式化听写题，兼容 grade_english_drill_session 与语音播放组件。"""
    return {
        "id": str(item.get("id") or f"eng_d_{uuid.uuid4().hex[:8]}"),
        "qtype": "dictation",
        "type": "dictation",
        "kind": "dictation",
        "prompt": str(item.get("prompt") or "听写句子（注意弱读、缩略与词尾音）：").strip(),
        "sentence": str(item.get("sentence") or "").strip(),
        "hint_zh": str(item.get("hint_zh") or "").strip(),
        "focus_words": [str(w).strip() for w in (item.get("focus_words") or []) if str(w or "").strip()][:6],
        "expression": copy.deepcopy(item.get("expression")) if isinstance(item.get("expression"), dict) else None,
        "tags": [str(t) for t in (item.get("tags") or []) if t],
        "source": source,
        "already_done": bool(already_done),
    }


def _matches_weak_tags(item: dict[str, Any], weak_tags: list[str]) -> bool:
    """判断题目是否命中近期薄弱标签或错因关键词。"""
    if not weak_tags:
        return False
    tags_lower = " ".join(str(t).lower() for t in (item.get("tags") or []))
    text_lower = " ".join([
        str(item.get("kind") or ""),
        str(item.get("prompt") or ""),
        str(item.get("explanation") or ""),
        str(item.get("sentence") or ""),
        str(item.get("hint_zh") or ""),
    ]).lower()
    hay = f"{tags_lower} {text_lower}"
    for w in weak_tags:
        token = str(w or "").strip().lower()
        if token and token in hay:
            return True
    return False


def _pick_from_pool(
    pool: list[dict[str, Any]],
    count: int,
    *,
    avoid_ids: set[str],
    avoid_prompts: set[str],
    weak_tags: list[str],
    preferred_kind: str = "",
    prioritize_weak: bool = False,
    shuffle: bool = True,
) -> list[dict[str, Any]]:
    """按防重复、补弱标签与目标题型优先级从候选池抽取题目。"""
    if not pool or count <= 0:
        return []

    def _key_text(it: dict[str, Any]) -> str:
        return str(it.get("sentence") or it.get("prompt") or "").strip().lower()

    fresh = [
        copy.deepcopy(it)
        for it in pool
        if str(it.get("id") or "") not in avoid_ids and _key_text(it) not in avoid_prompts
    ]
    seen = [
        copy.deepcopy(it)
        for it in pool
        if str(it.get("id") or "") in avoid_ids or _key_text(it) in avoid_prompts
    ]
    if shuffle:
        random.shuffle(fresh)
        random.shuffle(seen)

    def _rank(it: dict[str, Any]) -> tuple[int, int]:
        wk = 1 if (prioritize_weak and _matches_weak_tags(it, weak_tags)) else 0
        kd = 1 if (preferred_kind and str(it.get("kind") or "").lower() == preferred_kind.lower()) else 0
        return (-wk, -kd)

    fresh.sort(key=_rank)
    picked = fresh[:count]
    if len(picked) < count and seen:
        seen.sort(key=_rank)
        picked.extend(seen[: count - len(picked)])
    return picked


def _collect_mixed_prereq_pool(spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """在 mixed 模式下，抽取先修单元的少量题目与当前单元串联。"""
    prereqs = [str(p) for p in (spec.get("prerequisites") or []) if str(p) in _STAGE0_LOCAL_BANK]
    c_pool: list[dict[str, Any]] = []
    d_pool: list[dict[str, Any]] = []
    for pid in prereqs[-3:]:
        pb = _STAGE0_LOCAL_BANK.get(pid) or {}
        c_pool.extend(copy.deepcopy(pb.get("choices") or [])[:1])
        d_pool.extend(copy.deepcopy(pb.get("dictations") or [])[:1])
    return c_pool, d_pool


def _collect_prereq_titles(spec: dict[str, Any]) -> list[str]:
    """获取先修单元标题列表，供 prompt 上下文拼接。"""
    titles: list[str] = []
    for pid in spec.get("prerequisites") or []:
        ps = get_unit_practice_spec("english", str(pid))
        t = str(ps.get("title") or "").strip()
        if t:
            titles.append(t)
    return titles


def _inject_srs_expressions(task: dict[str, Any], due_expressions: list[dict] | None) -> list[dict]:
    """将到期表达库短语注入写作任务目标表达。"""
    srs_items = [
        copy.deepcopy(x)
        for x in (due_expressions or [])[:3]
        if isinstance(x, dict) and str(x.get("phrase") or "").strip()
    ]
    if srs_items:
        existing = list(task.get("target_expressions") or [])
        for it in srs_items:
            p = str(it.get("phrase") or "").strip()
            if p and p not in existing:
                existing.append(p)
        task["target_expressions"] = existing
    return srs_items


# ---------------------------------------------------------------------------
# 对外核心接口 1：本地兜底练习生成（严禁串题回 0.1）
# ---------------------------------------------------------------------------


def generate_english_practice_local(
    unit_id: str,
    *,
    practice_mode: str = "similar",
    task_type: str = "auto",
    weak_tags: list[str] | None = None,
    avoid_ids: set[str] | list[str] | tuple[str, ...] | None = None,
    avoid_prompts: list[str] | set[str] | tuple[str, ...] | None = None,
    due_expressions: list[dict] | None = None,
    mode: str = "lesson",
) -> dict[str, Any]:
    """按新版单元规约生成本地英语练习（写作任务或可自动评分的综合特训）。

    - Stage 0（0.1–0.10 / 0.exam）严格读取 _STAGE0_LOCAL_BANK 中对应单元主题题库，
      绝不使用 legacy_stage0_unit 串题回 0.1。
    - Stage 1–4 回退到原有分级题库并补齐统一字段（practice_mode、task_type、skill_ids 等）。
    """
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)
    pm_meta = get_practice_mode_meta(pm)
    spec = get_unit_practice_spec("english", uid)
    resolved_type = _normalize_task_type(task_type, uid)
    stage = int(spec.get("stage", get_eng_stage_for_unit(uid)))
    is_exam = str(mode or "").strip().lower() == "exam" or uid == "0.exam" or uid.endswith(".exam")
    avoid_id_set = {str(x).strip() for x in (avoid_ids or []) if str(x or "").strip()}
    avoid_prompt_set = {str(x).strip().lower() for x in (avoid_prompts or []) if str(x or "").strip()}
    wk_tags = [str(w).strip() for w in (weak_tags or []) if str(w or "").strip()]
    allowed = spec.get("allowed_range") or {}
    min_words = int(allowed.get("min_words") or (45 if is_exam else 35))

    # -------------------- 写作模式 --------------------
    if resolved_type == "writing":
        bank = _STAGE0_LOCAL_BANK.get(uid)
        if bank is not None:
            task = copy.deepcopy(bank["writing"])
            srs_items = _inject_srs_expressions(task, due_expressions)
            warmup = copy.deepcopy(bank["warmup"])
            already_done = str(task.get("task_id") or "") in avoid_id_set
            return {
                "course": "english",
                "track": "writing",
                "unit": uid,
                "origin_unit": uid,
                "stage": stage,
                "mode": "exam" if is_exam else "lesson",
                "practice_mode": pm,
                "practice_mode_label": pm_meta["label"],
                "task_type": "writing",
                "source": "local",
                "unit_title": str(spec.get("title") or uid),
                "title": str(spec.get("title") or uid),
                "objective": str(spec.get("objective") or ""),
                "focus": str(spec.get("objective") or ""),
                "min_words": min_words,
                "task": task,
                "rewrite_warmup": warmup,
                "srs_review_expressions": srs_items,
                "stage_exemplar": get_eng_stage_exemplar(stage),
                "skill_ids": list(spec.get("skill_ids") or []),
                "study_minutes": int(spec.get("study_minutes") or 35),
                "practice_minutes": int(spec.get("practice_minutes") or 60),
                "auto_generated": True,
                "already_done": already_done,
                "bank_exhausted": already_done,
            }

        # Stage 1–4 回退既有分级写作任务并补全统一元信息
        legacy_w = generate_english_writing_session(
            uid,
            mode="exam" if is_exam else "lesson",
            due_expressions=due_expressions,
            done_ids=avoid_id_set,
        )
        legacy_w.update({
            "origin_unit": uid,
            "practice_mode": pm,
            "practice_mode_label": pm_meta["label"],
            "task_type": "writing",
            "source": "local",
            "objective": str(spec.get("objective") or legacy_w.get("focus") or ""),
            "skill_ids": list(spec.get("skill_ids") or []),
            "study_minutes": int(spec.get("study_minutes") or 35),
            "practice_minutes": int(spec.get("practice_minutes") or 60),
        })
        return legacy_w

    # -------------------- 综合特训模式（可由 grade_english_drill_session 评分） --------------------
    bank = _STAGE0_LOCAL_BANK.get(uid)
    if bank is not None:
        choice_pool = copy.deepcopy(bank.get("choices") or [])
        dict_pool = copy.deepcopy(bank.get("dictations") or [])

        if pm == "mixed":
            extra_c, extra_d = _collect_mixed_prereq_pool(spec)
            choice_pool.extend(extra_c)
            dict_pool.extend(extra_d)

        # 按题型与考核模式调整题量配比，同时确保总有足够题量验证本单元能力
        if resolved_type == "dictation":
            n_choice = 3 if is_exam else 2
            n_dict = 2
        elif is_exam:
            n_choice = min(4, len(choice_pool))
            n_dict = min(2, len(dict_pool))
        else:
            n_choice = min(3, len(choice_pool))
            n_dict = min(2, len(dict_pool)) if dict_pool else 0

        # redo 模式保持原顺序便于重做对照；其余模式按防重复/补弱优先级抽取
        shuffle_flag = pm != "redo"
        prioritize_weak = pm == "targeted_weak" or bool(wk_tags)
        picked_c = _pick_from_pool(
            choice_pool,
            n_choice,
            avoid_ids=avoid_id_set,
            avoid_prompts=avoid_prompt_set,
            weak_tags=wk_tags,
            preferred_kind="" if resolved_type == "dictation" else resolved_type,
            prioritize_weak=prioritize_weak,
            shuffle=shuffle_flag,
        )
        picked_d = _pick_from_pool(
            dict_pool,
            n_dict,
            avoid_ids=avoid_id_set,
            avoid_prompts=avoid_prompt_set,
            weak_tags=wk_tags,
            preferred_kind="dictation",
            prioritize_weak=prioritize_weak,
            shuffle=shuffle_flag,
        )

        # 听写优先展示听写题，再接选择题；其余题型先选择题后听写题
        formatted_choices = [
            _format_choice_item(c, source="local", already_done=(str(c.get("id") or "") in avoid_id_set))
            for c in picked_c
        ]
        formatted_dicts = [
            _format_dictation_item(d, source="local", already_done=(str(d.get("id") or "") in avoid_id_set))
            for d in picked_d
        ]
        if resolved_type == "dictation":
            questions = [*formatted_dicts, *formatted_choices]
        else:
            questions = [*formatted_choices, *formatted_dicts]

        total_bank = len(bank.get("choices") or []) + len(bank.get("dictations") or [])
        done_in_bank = sum(
            1
            for it in [*(bank.get("choices") or []), *(bank.get("dictations") or [])]
            if str(it.get("id") or "") in avoid_id_set
        )
        return {
            "course": "english",
            "track": "drill",
            "unit": uid,
            "origin_unit": uid,
            "stage": stage,
            "mode": "exam" if is_exam else "lesson",
            "practice_mode": pm,
            "practice_mode_label": pm_meta["label"],
            "task_type": resolved_type,
            "source": "local",
            "title": str(spec.get("title") or uid),
            "objective": str(spec.get("objective") or ""),
            "focus": str(spec.get("objective") or ""),
            "skill_ids": list(spec.get("skill_ids") or []),
            "questions": questions,
            "choices": formatted_choices,
            "dictations": formatted_dicts,
            "rewrite_warmup": copy.deepcopy(bank.get("warmup")),
            "study_minutes": int(spec.get("study_minutes") or 35),
            "practice_minutes": int(spec.get("practice_minutes") or 60),
            "auto_generated": True,
            "bank_progress": {"done": done_in_bank, "total": total_bank},
            "bank_exhausted": done_in_bank >= total_bank and total_bank > 0,
        }

    # Stage 1–4 回退到原有分级题库并补全统一字段
    weak_item_stubs = [{"kind": "choice", "prompt": t} for t in wk_tags]
    legacy_d = generate_english_drill_session(
        uid,
        weak_items=weak_item_stubs,
        mode="exam" if is_exam else "lesson",
        done_ids=avoid_id_set,
    )
    qs = list(legacy_d.get("questions") or [])
    for q in qs:
        if "type" not in q:
            q["type"] = q.get("kind") or q.get("qtype") or "choice"
    choices = [q for q in qs if str(q.get("qtype") or "choice") != "dictation"]
    dictations = [q for q in qs if str(q.get("qtype") or "") == "dictation"]
    legacy_d.update({
        "origin_unit": uid,
        "practice_mode": pm,
        "practice_mode_label": pm_meta["label"],
        "task_type": resolved_type,
        "source": "local",
        "objective": str(spec.get("objective") or legacy_d.get("focus") or ""),
        "skill_ids": list(spec.get("skill_ids") or []),
        "choices": choices,
        "dictations": dictations,
        "study_minutes": int(spec.get("study_minutes") or 35),
        "practice_minutes": int(spec.get("practice_minutes") or 60),
    })
    return legacy_d


# ---------------------------------------------------------------------------
# AI 提示词与输出校验
# ---------------------------------------------------------------------------

_AI_DRILL_SYSTEM = (
    "你是严谨的英语素养命题教练，熟悉 CEFR A2–B2 教学与常见中文母语者迁移偏误。\n"
    "请严格依据给定的单元教学规约、训练模式与目标题型，生成可直接自动评分的 JSON 题组。\n"
    "硬性要求：\n"
    "1. 只输出一个合法 JSON 对象，不要附加 Markdown 解释。\n"
    "2. 所有题目必须紧扣当前单元真实主题（如冠词就只考冠词与不可数，听写就考弱读/缩略/词尾，语域就考对象切换），严禁跑题成通用搭配题。\n"
    "3. 每道 choice 必须有 4 个互斥清晰选项，answer 为 0~3 的整数，explanation 用简洁中文讲清正误依据。\n"
    "4. 每道 dictation 必须是一句自然英文（至少 5 个词），附准确中文提示 hint_zh 和 2–4 个 focus_words。\n"
    "5. 严禁照抄防重复清单里的题干或原句。\n"
    "JSON 结构：\n"
    '{"choices":[{"kind":"collocation|grammar_skeleton|dialogue_register|reading_cloze|translation|dictation",'
    '"prompt":"...","options":["A","B","C","D"],"answer":0,"explanation":"...","expression":{"phrase":"...","note":"..."}}],'
    '"dictations":[{"sentence":"...","hint_zh":"...","focus_words":["..."],"expression":{"phrase":"...","note":"..."}}]}\n'
    f"{PERSONAL_USE_COPYRIGHT_NOTE}"
)

_AI_WRITING_SYSTEM = (
    "你是严谨的英语写作教练，熟悉 CEFR A2–B2 交际写作与去中式表达教学。\n"
    "请严格依据给定的单元教学规约与训练模式，生成 1 个真实情境写作任务及两档范文。\n"
    "硬性要求：\n"
    "1. 只输出一个合法 JSON 对象，不要附加 Markdown 解释。\n"
    "2. 任务必须对齐当前单元知识点（如 0.4 必须要求冠词追踪与不可数名词，0.8 必须要求双语域改期/拒绝，0.10 必须要求衔接词与指代）。\n"
    "3. natural_exemplar（自然日常版）与 advanced_exemplar（进阶凝练版）均须达到最低词数要求，自然地道，零中式腔。\n"
    "4. 附 1 条对齐本单元高频错误的改写热身 rewrite_warmup。\n"
    "JSON 结构：\n"
    '{"task":{"title":"...","scenario_zh":"...","source_excerpt":"...","prompt_en":"...",'
    '"required_points":["..."],"target_expressions":["..."],"natural_exemplar":"...",'
    '"advanced_exemplar":"...","keywords":["..."]},'
    '"rewrite_warmup":{"bad":"...","hint":"...","ref":"..."}}\n'
    f"{PERSONAL_USE_COPYRIGHT_NOTE}"
)


def _validate_ai_choices(raw_choices: Any, limit: int, default_kind: str) -> list[dict[str, Any]]:
    """校验 AI 生成的选择题列表，过滤缺字段或越界项。"""
    out: list[dict[str, Any]] = []
    if not isinstance(raw_choices, list):
        return out
    for item in raw_choices:
        if len(out) >= limit:
            break
        if not isinstance(item, dict):
            continue
        prompt_text = str(item.get("prompt") or "").strip()
        raw_opts = item.get("options")
        opts = [str(o or "").strip() for o in raw_opts] if isinstance(raw_opts, list) else []
        expl = str(item.get("explanation") or "").strip()
        try:
            ans = int(item.get("answer"))
        except Exception:
            continue
        if not prompt_text or len(opts) != 4 or any(not o for o in opts) or not (0 <= ans <= 3) or not expl:
            continue
        kind = str(item.get("kind") or default_kind).strip()
        if kind not in ENG_TASK_TYPES:
            kind = default_kind
        raw_expr = item.get("expression")
        expr = None
        if isinstance(raw_expr, dict) and str(raw_expr.get("phrase") or "").strip():
            expr = {
                "phrase": str(raw_expr.get("phrase") or "").strip()[:80],
                "note": str(raw_expr.get("note") or "").strip()[:120],
            }
        out.append({
            "id": f"ai_eng_c_{uuid.uuid4().hex[:8]}",
            "kind": kind,
            "prompt": prompt_text[:320],
            "options": [o[:200] for o in opts],
            "answer": ans,
            "explanation": expl[:320],
            "expression": expr,
            "tags": [kind, "ai"],
        })
    return out


def _validate_ai_dictations(raw_dicts: Any, limit: int) -> list[dict[str, Any]]:
    """校验 AI 生成的听写题列表，过滤词数不足或缺少中文提示的项。"""
    out: list[dict[str, Any]] = []
    if not isinstance(raw_dicts, list):
        return out
    for item in raw_dicts:
        if len(out) >= limit:
            break
        if not isinstance(item, dict):
            continue
        sent = str(item.get("sentence") or "").strip()
        hint_zh = str(item.get("hint_zh") or "").strip()
        if len(_ENG_WORD_RE.findall(sent)) < 4 or not hint_zh:
            continue
        raw_fw = item.get("focus_words")
        fw = [str(w).strip()[:40] for w in raw_fw if str(w or "").strip()][:5] if isinstance(raw_fw, list) else []
        raw_expr = item.get("expression")
        expr = None
        if isinstance(raw_expr, dict) and str(raw_expr.get("phrase") or "").strip():
            expr = {
                "phrase": str(raw_expr.get("phrase") or "").strip()[:80],
                "note": str(raw_expr.get("note") or "").strip()[:120],
            }
        out.append({
            "id": f"ai_eng_d_{uuid.uuid4().hex[:8]}",
            "sentence": sent[:260],
            "hint_zh": hint_zh[:180],
            "focus_words": fw,
            "expression": expr,
            "tags": ["dictation", "ai"],
        })
    return out


def _with_fallback_note(session: dict[str, Any], reason: str) -> dict[str, Any]:
    """标记降级来源与中文原因说明。"""
    out = copy.deepcopy(session)
    out["source"] = "local"
    out["fallback_note"] = str(reason or "AI 暂不可用，已切换至本单元对齐的本地兜底题库。")
    return out


# ---------------------------------------------------------------------------
# 对外核心接口 2：AI 驱动动态练习生成（失败优雅降级回本地）
# ---------------------------------------------------------------------------


def generate_english_practice_with_ai(
    profile: dict | None,
    unit_id: str,
    *,
    practice_mode: str = "similar",
    task_type: str = "auto",
    weak_tags: list[str] | None = None,
    avoid_ids: set[str] | list[str] | tuple[str, ...] | None = None,
    avoid_prompts: list[str] | set[str] | tuple[str, ...] | None = None,
    due_expressions: list[dict] | None = None,
    mode: str = "lesson",
    chat_fn=None,
) -> dict[str, Any]:
    """基于统一规约与 build_practice_prompt_context 调用 AI 动态出题。

    支持 7 类题型与 8 种训练模式；当无可用模型、请求异常或 JSON 校验失败时，
    优雅降级为 generate_english_practice_local，并写入 source="local" 与 fallback_note。
    """
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)
    pm_meta = get_practice_mode_meta(pm)
    spec = get_unit_practice_spec("english", uid)
    resolved_type = _normalize_task_type(task_type, uid)
    stage = int(spec.get("stage", get_eng_stage_for_unit(uid)))
    is_exam = str(mode or "").strip().lower() == "exam" or uid == "0.exam" or uid.endswith(".exam")
    allowed = spec.get("allowed_range") or {}
    min_words = int(allowed.get("min_words") or (45 if is_exam else 35))
    wk_tags = [str(w).strip() for w in (weak_tags or []) if str(w or "").strip()]
    avoid_list = [str(p).strip()[:100] for p in (avoid_prompts or []) if str(p or "").strip()]

    local_fallback = generate_english_practice_local(
        uid,
        practice_mode=pm,
        task_type=resolved_type,
        weak_tags=wk_tags,
        avoid_ids=avoid_ids,
        avoid_prompts=avoid_prompts,
        due_expressions=due_expressions,
        mode=mode,
    )

    if not pm_meta.get("uses_ai", True):
        return local_fallback

    if not profile and chat_fn is None:
        return _with_fallback_note(local_fallback, "未配置 AI 模型，已使用本单元对齐的本地兜底题库。")

    if chat_fn is None:
        try:
            from ai_assist import chat_messages as _chat
            chat_fn = _chat
        except Exception:
            return _with_fallback_note(local_fallback, "AI 调用模块不可用，已切换至本地兜底题库。")

    ctx_block = build_practice_prompt_context(
        spec,
        pm,
        weak_tags=wk_tags,
        avoid_families=avoid_list,
        prereq_titles=_collect_prereq_titles(spec) if pm == "mixed" else None,
    )
    type_meta = ENG_TASK_TYPES[resolved_type]

    # -------------------- 写作模式 --------------------
    if resolved_type == "writing":
        srs_phrases = [
            str(x.get("phrase") or "").strip()
            for x in (due_expressions or [])[:3]
            if isinstance(x, dict) and str(x.get("phrase") or "").strip()
        ]
        user_prompt = (
            f"{ctx_block}\n"
            f"目标题型：{resolved_type}（{type_meta['label']}）— {type_meta['desc']}\n"
            f"最低词数：不少于 {min_words} 词（两档范文均须达到此词数）\n"
            f"CEFR 范围：{allowed.get('cefr') or ENG_STAGES[min(stage, len(ENG_STAGES) - 1)].get('cefr', 'A2-B1')}\n"
            f"表达库到期回流短语：{'；'.join(srs_phrases) if srs_phrases else '无'}\n"
            "请生成全新交际写作任务与双档范文。"
        )
        try:
            raw = _call_english_chat(
                chat_fn,
                profile,
                _AI_WRITING_SYSTEM,
                user_prompt,
                temperature=0.65,
                max_tokens=4096,
                timeout=120,
                task_label="英语动态出题",
            )
        except Exception:
            return _with_fallback_note(local_fallback, "AI 生成写作任务失败，已切换至本地兜底题库。")

        obj = _extract_json_obj(raw)
        t_raw = obj.get("task") if isinstance(obj, dict) else None
        if not isinstance(t_raw, dict):
            return _with_fallback_note(local_fallback, "AI 返回格式无效，已切换至本地兜底题库。")

        title = str(t_raw.get("title") or "").strip()[:120]
        scenario_zh = str(t_raw.get("scenario_zh") or "").strip()[:420]
        prompt_en = str(t_raw.get("prompt_en") or "").strip()[:420]
        natural_ex = str(t_raw.get("natural_exemplar") or "").strip()[:2000]
        advanced_ex = str(t_raw.get("advanced_exemplar") or "").strip()[:2000] or natural_ex
        req_pts = [str(p).strip()[:120] for p in (t_raw.get("required_points") or []) if str(p or "").strip()][:4]
        if not (title and scenario_zh and prompt_en and natural_ex and req_pts):
            return _with_fallback_note(local_fallback, "AI 写作任务缺少必填字段，已切换至本地兜底题库。")

        # 用本地 detect_chinglish 做一道快速质量参考提示
        exemplar_warnings = detect_chinglish(natural_ex)
        tgt_exprs = [str(e).strip()[:80] for e in (t_raw.get("target_expressions") or []) if str(e or "").strip()][:6]
        kws = [str(k).strip().lower()[:40] for k in (t_raw.get("keywords") or []) if str(k or "").strip()][:8]
        if not kws:
            kws = [w.lower() for w in _ENG_WORD_RE.findall(prompt_en) if len(w) >= 4][:6]

        task = {
            "task_id": f"ai_eng_w_{uid.replace('.', '_')}_{uuid.uuid4().hex[:8]}",
            "title": title,
            "scenario_zh": scenario_zh,
            "source_excerpt": str(t_raw.get("source_excerpt") or "").strip()[:600],
            "prompt_en": prompt_en,
            "required_points": req_pts,
            "target_expressions": tgt_exprs,
            "natural_exemplar": natural_ex,
            "advanced_exemplar": advanced_ex,
            "keywords": kws,
        }
        srs_items = _inject_srs_expressions(task, due_expressions)
        warmup = copy.deepcopy(local_fallback.get("rewrite_warmup"))
        w_raw = obj.get("rewrite_warmup")
        if isinstance(w_raw, dict) and str(w_raw.get("bad") or "").strip() and str(w_raw.get("ref") or "").strip():
            warmup = {
                "bad": str(w_raw.get("bad") or "").strip()[:220],
                "hint": str(w_raw.get("hint") or "").strip()[:160],
                "ref": str(w_raw.get("ref") or "").strip()[:220],
            }

        return {
            "course": "english",
            "track": "writing",
            "unit": uid,
            "origin_unit": uid,
            "stage": stage,
            "mode": "exam" if is_exam else "lesson",
            "practice_mode": pm,
            "practice_mode_label": pm_meta["label"],
            "task_type": "writing",
            "source": "ai",
            "unit_title": str(spec.get("title") or uid),
            "title": str(spec.get("title") or uid),
            "objective": str(spec.get("objective") or ""),
            "focus": str(spec.get("objective") or ""),
            "min_words": min_words,
            "task": task,
            "rewrite_warmup": warmup,
            "srs_review_expressions": srs_items,
            "stage_exemplar": get_eng_stage_exemplar(stage),
            "skill_ids": list(spec.get("skill_ids") or []),
            "study_minutes": int(spec.get("study_minutes") or 35),
            "practice_minutes": int(spec.get("practice_minutes") or 60),
            "exemplar_chinglish_hits": exemplar_warnings,
            "auto_generated": True,
            "already_done": False,
            "bank_exhausted": False,
        }

    # -------------------- 综合特训模式 --------------------
    if resolved_type == "dictation":
        need_c = 3 if is_exam else 2
        need_d = 3 if is_exam else 2
    else:
        need_c = 4 if is_exam else 3
        need_d = 2

    user_prompt = (
        f"{ctx_block}\n"
        f"目标题型：{resolved_type}（{type_meta['label']}）— {type_meta['desc']}\n"
        f"CEFR 范围：{allowed.get('cefr') or ENG_STAGES[min(stage, len(ENG_STAGES) - 1)].get('cefr', 'A2-B1')}\n"
        f"题量要求：\n"
        f"- choices：严格 {need_c} 道（优先使用 kind={resolved_type}，可适度混合本单元相关题型）\n"
        f"- dictations：严格 {need_d} 道（句长 6–16 词，贴合本单元主题）\n"
        "请只输出符合要求的 JSON 对象。"
    )
    try:
        raw = _call_english_chat(
            chat_fn,
            profile,
            _AI_DRILL_SYSTEM,
            user_prompt,
            temperature=0.6,
            max_tokens=4096,
            timeout=120,
            task_label="英语动态出题",
        )
    except Exception:
        return _with_fallback_note(local_fallback, "AI 出题请求失败，已切换至本单元对齐的本地兜底题库。")

    obj = _extract_json_obj(raw)
    if not isinstance(obj, dict):
        return _with_fallback_note(local_fallback, "AI 返回 JSON 解析失败，已切换至本地兜底题库。")

    ai_choices = _validate_ai_choices(obj.get("choices"), need_c, resolved_type)
    ai_dicts = _validate_ai_dictations(obj.get("dictations"), need_d)
    if not ai_choices and not ai_dicts:
        return _with_fallback_note(local_fallback, "AI 未生成有效题目，已切换至本地兜底题库。")

    formatted_choices = [_format_choice_item(c, source="ai", already_done=False) for c in ai_choices]
    formatted_dicts = [_format_dictation_item(d, source="ai", already_done=False) for d in ai_dicts]
    if resolved_type == "dictation":
        questions = [*formatted_dicts, *formatted_choices]
    else:
        questions = [*formatted_choices, *formatted_dicts]

    return {
        "course": "english",
        "track": "drill",
        "unit": uid,
        "origin_unit": uid,
        "stage": stage,
        "mode": "exam" if is_exam else "lesson",
        "practice_mode": pm,
        "practice_mode_label": pm_meta["label"],
        "task_type": resolved_type,
        "source": "ai",
        "title": str(spec.get("title") or uid),
        "objective": str(spec.get("objective") or ""),
        "focus": str(spec.get("objective") or ""),
        "skill_ids": list(spec.get("skill_ids") or []),
        "questions": questions,
        "choices": formatted_choices,
        "dictations": formatted_dicts,
        "rewrite_warmup": copy.deepcopy(local_fallback.get("rewrite_warmup")),
        "study_minutes": int(spec.get("study_minutes") or 35),
        "practice_minutes": int(spec.get("practice_minutes") or 60),
        "auto_generated": True,
        "bank_exhausted": False,
    }


__all__ = [
    "ENG_TASK_TYPES",
    "generate_english_practice_local",
    "generate_english_practice_with_ai",
]
