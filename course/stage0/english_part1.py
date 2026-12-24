# -*- coding: utf-8 -*-
"""英语素养 Stage 0 旗舰课程（Part 1：单元 0.1–0.5，CEFR A2 → B1 衔接）。"""

from __future__ import annotations

from .schema import (
    make_auto_check,
    make_citation,
    make_competency_entry,
    make_guided,
    make_lesson,
    make_media,
    make_rubric,
    make_task,
)

_U1_DEMO_TEXT = (
    "Maya: Morning, Leo! Look at the window—there is heavy rain outside. "
    "Could you turn on the desk lamp? It is too dark to read a book here.\n"
    "Leo: Sure, done. Did you make a decision about the weekend trip yet?\n"
    "Maya: Yes, I finally made a decision to stay in town. I still have a lot of work to do, "
    "and I want to make real progress on my design notes before Monday.\n"
    "Leo: That makes sense. I will make breakfast in ten minutes—eggs and toast. "
    "Can you do the dishes afterward while I take a quick look at the bus schedule?\n"
    "Maya: Deal! After we have breakfast, I will take the 10:15 bus to the library, "
    "do some quiet reading, and get ready for next week's group talk. "
    "Let's also take umbrellas and heavy coats so we do not get soaked on the short walk down the street."
)

_U2_DEMO_TEXT = (
    "Hi everyone, here is the schedule for our study session on Friday. "
    "We will meet in Room 3 on the second floor of the library building. "
    "Please arrive at the main entrance at 2:15 p.m. so we can walk upstairs together and start on time at 2:30 p.m. "
    "Our reading workshop will run for two hours, and nobody should check phones during the group discussion. "
    "There is a short break in the middle, and warm tea will be on the side table by the window. "
    "You can also pick up extra worksheets on the front desk before we begin. "
    "If you want feedback on your draft, please upload your notes by Thursday evening, "
    "because I need time to read them in the morning before class. "
    "The study room stays open until 5:30 p.m., so you can stay there in the late afternoon to finish your summary. "
    "See you on Friday!"
)

_U3_DEMO_TEXT = (
    "There was a heavy storm in our neighborhood yesterday, and the power went out right before dinner. "
    "At first, it was hard to see anything in the hallway. I found a small flashlight on the shelf, "
    "so we could move around safely. My roommate was worried about our group slides because her laptop battery was low. "
    "She stayed calm; she wrote the outline on paper while the room was dark. "
    "It took almost forty minutes for the electricity to come back. "
    "During that time, it was quiet across the whole street, and we talked near the window until the streetlights returned. "
    "There were three other teams in our building, and everyone kept working by phone light. "
    "Because we saved our files early, we did not lose a single page. "
    "It is always helpful to keep a backup copy on a drive before a tight deadline."
)

# Antoine de Saint-Exupéry, The Little Prince, trans. Katherine Woods (1943), Chapter 1
_U4_DEMO_TEXT = (
    "Once when I was six years old I saw a magnificent picture in a book, called True Stories from Nature, "
    "about the primeval forest. It was a picture of a boa constrictor in the act of swallowing an animal. "
    "Here is a copy of the drawing. "
    "In the book it said: \"Boa constrictors swallow their prey whole, without chewing it. "
    "After that they are not able to move, and they sleep through the six months that they need for digestion.\" "
    "I pondered deeply, then, over the adventures of the jungle. "
    "And after some work with a colored pencil I succeeded in making my first drawing. "
    "My Drawing Number One. It looked something like this: "
    "I showed my masterpiece to the grown-ups, and asked them whether the drawing frightened them. "
    "But they answered: \"Frighten? Why should anyone be frightened by a hat?\" "
    "My drawing was not a picture of a hat. It was a picture of a boa constrictor digesting an elephant."
)

_U5_DEMO_TEXT = (
    "Usually I take the morning train to campus and study in the quiet corner near the window. "
    "I prefer quiet spaces because I need to focus when I read dense articles. "
    "My friends often ask why I sit at the same table every morning, and I tell them the light there helps me think clearly. "
    "However, this week is different. Workers are repairing the second floor of our building, "
    "so I am working at a small café down the street for a few days. "
    "Right now, two classmates are sitting across from me, and they are checking slides for Friday's talk. "
    "I know both of them well, and I believe their topic belongs to a practical part of our course. "
    "Someone just left a green notebook on the chair beside me. "
    "I understand that it belongs to the café manager, because her name is on the cover. "
    "Even though the street outside is noisy today, I am getting more writing done than I expected."
)


ENGLISH_UNITS_1_TO_5: dict[str, dict] = {
    "0.1": make_lesson(
        "0.1",
        "0.1 高频动宾搭配：make / do / take / have / get",
        "区分 make / do / take / have / get 的核心分工，摆脱 big rain、open the light、do a decision、see a book 等逐字直译，写出自然准确的日常短段。",
        ["english.s0.collocation", "english.s0.delexical_verbs", "english.s0.l1_transfer"],
        {
            "english.s0.collocation": make_competency_entry("english", "accuracy"),
            "english.s0.delexical_verbs": make_competency_entry("english", "transfer"),
            "english.s0.l1_transfer": make_competency_entry("english", "comprehension"),
        },
        benchmark_ref="CEFR A2 → B1 · Cambridge A2 Key / B1 Preliminary 核心词汇 · English Collocations in Use (Units 1–10)",
        estimated_minutes=35,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：不查词典时，你能立刻区分 make a decision 与 do homework、heavy rain 与 strong wind、turn on 与 open 的适用边界吗？",
            "pass_hint": "能把动宾按“产出/执行/获取/开启”分清并各自造一个准确短句，即可直奔独立迁移任务。",
        },
        concept_brief=[
            {
                "title": "五大高频轻动词（Delexical Verbs）分工矩阵",
                "body": "英文里的“做/拿/有/变得”往往由名词决定动词。先看名词是“创造出来的结果”“要执行的事务”还是“身体经历/交通乘坐”，再锁定动词，不要把中文里的“做”一律翻成 do 或 make。",
                "media": make_media(
                    "table",
                    headers=["动词", "核心语义倾向", "高频宾语搭配", "常见误译（避坑）"],
                    rows=[
                        ["make", "创造、产出、形成结果", "make a decision, make breakfast, make a mistake, make progress", "do a decision / do breakfast"],
                        ["do", "执行事务、日常劳务、活动", "do homework, do the dishes, do research, do exercise, do a favor", "make homework / make the dishes"],
                        ["take", "搭乘、抓取、记录、服用、耗时", "take a bus, take a photo, take notes, take medicine, take time", "eat medicine / see notes"],
                        ["have", "拥有、饮食、经历、举行互动", "have breakfast, have a meeting, have a look, have trouble", "open a meeting / eat a meeting"],
                        ["get", "获得、收到、进入某种状态", "get ready, get dressed, get a message, get better, get soaked", "become ready / take a message(自用)"],
                    ],
                ),
            },
            {
                "title": "高频形名 / 动宾直译纠偏表",
                "body": "中文里“大雨、开灯、做决定、看书”表面结构相似，但英文各自对应完全不同的固定词组。记住这四组高频锚点，能立刻消掉日常写作里最刺眼的翻译腔。",
                "media": make_media(
                    "table",
                    headers=["中文习惯说法", "常见错译（勿用）", "地道英文搭配", "搭配逻辑说明"],
                    rows=[
                        ["下大雨 / 下大雪", "big rain / large snow", "heavy rain / heavy snow", "雨雪雾的强度用 heavy；风大用 strong (strong wind)"],
                        ["开灯 / 关电视", "open the light / close the TV", "turn on (switch on) the light / turn off the TV", "电器、灯光与开关用 turn on/off；门窗书本才用 open/close"],
                        ["做决定", "do a decision", "make a decision", "decision 是经思考后“产出”的结果，固定归 make"],
                        ["看书 / 看报", "see a book / see a newspaper", "read a book / read a newspaper", "see 只表视觉映入；阅读文字内容必须用 read"],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "弱例 vs 强例：清理逐字直译后的动宾搭配",
            "weak": "Yesterday had a big rain, so I stayed at home. I opened the light in my room, see a book for an hour, and then did a decision to finish my homework first.",
            "strong": "There was heavy rain yesterday, so I stayed at home. I turned on the desk lamp, read a book for an hour, and made a decision to finish my homework first.",
            "shifts": [
                "big rain → heavy rain：描写雨雪密度与强度时用 heavy，不用 big。",
                "opened the light → turned on the desk lamp：开启灯具或电器用 turn on / switch on，不用 open。",
                "see a book → read a book：阅读书面文字用 read，see 仅表示“看见物体本身”。",
                "did a decision → made a decision：“作出决定”属于形成结果，固定搭配为 make a decision。",
            ],
        },
        demo={
            "material": _U1_DEMO_TEXT,
            "media": make_media("tts", text=_U1_DEMO_TEXT, lang="en-US"),
            "steps": (
                "① 捕捉天气与电器动作：heavy rain 取代 big rain；turn on the desk lamp 取代 open the light；read a book 取代 see a book。\n"
                "② 看 make 的“产出”线：make a decision（做决定）、make progress（取得进展）、make breakfast（做早饭）都在产出新结果。\n"
                "③ 看 do 的“事务”线：do the dishes（洗碗）、do some quiet reading（看一会儿书）都是具体任务或活动。\n"
                "④ 看 take / have / get 的分工：take a quick look / take the 10:15 bus / take umbrellas；have breakfast；get ready / get soaked。"
            ),
            "pitfall": "把“做”一刀切译成 do（写出 do a decision、do breakfast），或把开关灯与看书直接套用 open the light、see a book。",
        },
        guided_practice=[
            make_guided(
                "en01-g1",
                "选出最自然地道的一项完成句子（请输入选项序号 0 / 1 / 2 / 3）：\n\"Because of the ___ outside, we ___ to cancel the picnic and stay indoors.\"",
                "先排除把“大雨”直译为 big/large rain 的选项，再核对 decision 搭配哪一个轻动词。",
                "雨雪用 heavy；“作决定”产出结论，归 make。",
                "正确答案是 1（heavy rain / made a decision）。big rain、large rain 属中式直译，do a decision 与 had/got a decision 均不符合英文高频搭配。",
                skill_ids=["english.s0.collocation", "english.s0.l1_transfer"],
                kind="choice",
                options=[
                    "big rain / did a decision",
                    "heavy rain / made a decision",
                    "large rain / had a decision",
                    "big rain / got a decision",
                ],
                answer=1,
                auto_check=make_auto_check("choice", answer=1),
            ),
            make_guided(
                "en01-g2",
                "选出最自然地道的一项完成对话（请输入选项序号 0 / 1 / 2 / 3）：\n\"It is getting dark in here. Could you ___ so I can ___?\"",
                "开灯是电器开关动作，不能用 open；阅读书本文字不能用 see 或不及物的 look。",
                "开灯用 turn on the light；看书用 read my book。",
                "正确答案是 2（turn on the light / read my book）。开关灯具用 turn on/off；阅读文字内容固定用 read。",
                skill_ids=["english.s0.l1_transfer"],
                kind="choice",
                options=[
                    "open the light / see my book",
                    "open the lamp / look my book",
                    "turn on the light / read my book",
                    "open the power / watch my book",
                ],
                answer=2,
                auto_check=make_auto_check("choice", answer=2),
            ),
            make_guided(
                "en01-g3",
                "听下方音频，逐词听写完整英文句子（只输入听到的英文句子，勿加中文说明）。",
                "注意听出四个高频搭配：made breakfast、did the dishes、took her umbrella、heavy rain。",
                "时态为一般过去时（made / did / took），结尾有 because of the heavy rain。",
                "参考原文：Before leaving home, Maya made breakfast, did the dishes, and took her umbrella because of the heavy rain.",
                skill_ids=["english.s0.collocation", "english.s0.delexical_verbs"],
                kind="dictation",
                material="点击上方音频按钮听写句子（支持 0.8x 慢速、1.0x 常速与英音切换），根据听到的内容逐词拼写。",
                media=make_media(
                    "tts",
                    text="Before leaving home, Maya made breakfast, did the dishes, and took her umbrella because of the heavy rain.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="Before leaving home, Maya made breakfast, did the dishes, and took her umbrella because of the heavy rain.",
                ),
            ),
            make_guided(
                "en01-g4",
                "辨析 make / do / take / have / get，选出唯一全部搭配正确的一组（请输入选项序号 0 / 1 / 2 / 3）：\n\"To ___ real progress in speaking, you should ___ notes during meetings and ___ ready to ask short questions.\"",
                "逐空检查三个名词/状态词的固定动词：progress（产出进展）、notes（记录笔记）、ready（进入准备状态）。",
                "make progress、take notes、get ready。",
                "正确答案是 0（make / take / get）。do progress、make notes(此处语境指记笔记通常用 take notes，且后两空错配)、have ready 均不地道。",
                skill_ids=["english.s0.delexical_verbs"],
                kind="choice",
                options=[
                    "make / take / get",
                    "do / make / take",
                    "take / do / make",
                    "get / have / do",
                ],
                answer=0,
                auto_check=make_auto_check("choice", answer=0),
            ),
        ],
        independent_tasks=[
            make_task(
                "en01-i1",
                "english.s0.01.rainy_evening_plan",
                "Context: Rain starts pouring right before dinner, so you change your evening plan and stay inside.",
                "写一段不少于 55 词的英文短段，交代天气变化、你在屋里开启灯具或阅读的安排，并自然用上至少 4 个不同的 make / do / take / have / get 动宾搭配（禁止出现 big rain / open the light / do a decision / see a book）。",
                [
                    "不少于 55 词，句意完整连贯",
                    "至少包含 4 个自然的 make/do/take/have/get 搭配",
                    "天气、开关灯、决定或阅读表达地道，无逐字直译",
                ],
                "示范思路：写明 heavy rain、turn on the light/lamp、make a decision、read a book、make dinner / do the dishes / have tea / get ready 等搭配，并留意过去时或将来时态一致。",
                skill_ids=["english.s0.collocation", "english.s0.delexical_verbs", "english.s0.l1_transfer"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["make|makes|making|made", "do|does|doing|did|done", "take|takes|taking|took|taken", "have|has|having|had", "get|gets|getting|got|gotten"], min_keyword_matches=4),
                rubric_levels=make_rubric(
                    "词数不足 55 词，或出现 big rain / open the light / do a decision / see a book 等直译错误。",
                    "达到 55 词以上，包含至少 3–4 个正确的动宾搭配，无高危直译，表达清楚。",
                    "搭配丰富自然（兼顾 make/do/take/have/get 与地道形容词），场景连贯且时态统一。",
                ),
            ),
            make_task(
                "en01-i2",
                "english.s0.01.dictation_evening_routine",
                "点击上方音频按钮听写句子（支持 0.8x 慢速与英音），将听到的英文完整拼写出来（只写句子正文）。",
                "完整听写你听到的英文句子，重点核对过去时动词搭配与冠词拼写。",
                [
                    "核心动词搭配（turned on / made / read / having）逐词准确",
                    "heavy rain 与 a quick decision 拼写无漏词",
                ],
                "参考原文：After the heavy rain stopped, Leo turned on the light, made a quick decision, and read a book before having dinner.",
                skill_ids=["english.s0.collocation", "english.s0.l1_transfer"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="After the heavy rain stopped, Leo turned on the light, made a quick decision, and read a book before having dinner.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="After the heavy rain stopped, Leo turned on the light, made a quick decision, and read a book before having dinner.",
                ),
                rubric_levels=make_rubric(
                    "漏掉核心搭配动词或将 heavy rain / turned on / made 拼写成直译错词，正确率低于合格线。",
                    "主干词汇与核心搭配准确，仅存在极少数虚词或单复数小瑕。",
                    "逐词与原文一致，搭配、过去式与冠词零失误。",
                ),
            ),
        ],
        delayed_retests=[
            make_task(
                "en01-r1",
                "english.s0.01.retest_weekend_errands",
                "New context: Describe a busy weekend morning when you had to adjust your schedule, finish household tasks, and head out.",
                "隔日用不少于 55 词的英文回忆你（或虚构人物）上周末上午的一段安排，使用一般过去时，自然融入至少 4 个 make / do / take / have / get 搭配（需包含 made / took / had）。",
                [
                    "不少于 55 词，使用一般过去时叙述",
                    "准确运用 made / took / had 等至少 4 组动宾搭配",
                    "无 big rain / open the light / do a decision / see a book 等直译错误",
                ],
                "参考方向：Yesterday morning I got up at eight, made coffee, and had a quick breakfast. Because there was heavy rain, I made a decision to take the subway instead of walking, and did some reading on the way.",
                skill_ids=["english.s0.collocation", "english.s0.delexical_verbs"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["made", "took", "had"]),
                rubric_levels=make_rubric(
                    "未用一般过去时或词数不足 55 词，动宾搭配出现明显直译错配。",
                    "过去时基本一致，准确用到 made / took / had 等核心搭配，意思清楚。",
                    "动词轻重分工自然，细节生动且全程无直译腔，能自主迁移到新话题。",
                ),
            ),
            make_task(
                "en01-r2",
                "english.s0.01.retest_clinic_dictation",
                "点击上方音频按钮听写新语境句子（只输入听到的英文句子）。",
                "逐词听写音频中的句子，注意区分 got ready、took her medicine 与 did some light reading。",
                [
                    "got ready / took her medicine / did some light reading 全部准确",
                    "介词与冠词无遗漏",
                ],
                "参考原文：She got ready early, took her medicine after breakfast, and did some light reading while waiting at the clinic.",
                skill_ids=["english.s0.delexical_verbs", "english.s0.l1_transfer"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="She got ready early, took her medicine after breakfast, and did some light reading while waiting at the clinic.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="She got ready early, took her medicine after breakfast, and did some light reading while waiting at the clinic.",
                ),
                rubric_levels=make_rubric(
                    "核心动宾搭配（got / took / did）混淆或大面积漏词。",
                    "核心动宾搭配准确，句意完整，允许极个别功能词小误差。",
                    "全句逐词精准还原，尤其正确区分 take medicine 与 do reading。",
                ),
            ),
        ],
        daily_collection=[
            "建一页“动词—名词”双向小卡：分别以 make / do / take / have / get 为中心，各收 3 个你本周真实用到过的新搭配。",
            "专门开一条“直译黑名单”笔记：写下 heavy rain、turn on the light、make a decision、read a book，每次写作交稿前扫一遍。",
        ],
        practice=[
            "写 4 句“明早清单”，刻意要求每句至少包含一个不同的 make / do / take / have / get 搭配，并大声朗读检查顺口度。",
            "拿自己以前写过的一段英文日记，专查动词和天气/电器形容词，把所有逐字翻译替换成地道搭配。",
        ],
        sources=[
            {
                "type": "reference",
                "citation": "Michael McCarthy & Felicity O'Dell, English Collocations in Use (Intermediate), Units 1–10",
                "note": "高频轻动词 make / do / take / have / get 与强弱天气搭配体系参考。",
            },
            {
                "type": "reference",
                "citation": "Cambridge English A2 Key & B1 Preliminary Vocabulary List",
                "note": "Stage 0 核心日常交际词汇与动宾搭配范围锚点。",
            },
        ],
    ),
    "0.2": make_lesson(
        "0.2",
        "0.2 时间与空间介词矩阵：in / on / at 与 for / during / by / until",
        "建立“容器—表面—坐标点”三维空间时间矩阵，并分清持续时长（for）、事件窗口（during）、最晚截止（by）与状态终点（until），做到介词选择有据可依。",
        ["english.s0.preposition", "english.s0.time_boundary", "english.s0.spatial_frame"],
        {
            "english.s0.preposition": make_competency_entry("english", "accuracy"),
            "english.s0.time_boundary": make_competency_entry("english", "comprehension"),
            "english.s0.spatial_frame": make_competency_entry("english", "transfer"),
        },
        benchmark_ref="CEFR A2 → B1 · Raymond Murphy Essential Grammar in Use (Units 103–108) & English Grammar in Use (Units 119–125)",
        estimated_minutes=38,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：为什么同样说地点和截止期，英文会区分 in Room 3、on the second floor、at the entrance，以及 submit by Friday 与 stay open until Friday？",
            "pass_hint": "能说出三维空间隐喻（容器/平面/点）以及 by 与 until 的动作性质差别，即可快速核对矩阵并进入迁移任务。",
        },
        concept_brief=[
            {
                "title": "时间 × 空间三维坐标矩阵（in / on / at）",
                "body": "不要死背零散例句！英文介词 in / on / at 在时间与空间上共享同一套几何隐喻：in 是“有边界的容器/长时段”，on 是“接触的表面/日历的某一天”，at 是“精确的坐标点/钟点时刻”。凡带有明确门牌或房间号的封闭室内空间（如 in Room 3），按“容器”处理用 in。",
                "media": make_media(
                    "table",
                    headers=["介词", "核心几何隐喻", "时间维度（从大到点）", "空间维度（容器 / 平面 / 点）", "必背高频锚点"],
                    rows=[
                        [
                            "in",
                            "三维封闭容器 / 长时段范围",
                            "年份、季节、月份、早中晚泛指时段：in 2026, in summer, in July, in the morning",
                            "封闭房间、建筑内部、城市国家、容器内：in Room 3, in the library, in Beijing, in the bag",
                            "in Room 3 / in the morning / in ten minutes（……之后）",
                        ],
                        [
                            "on",
                            "二维接触表面 / 日历单日格",
                            "星期几、具体日期、带修饰的某天时段：on Friday, on May 4, on Monday morning",
                            "物体表面、楼层、街道线路、屏幕页面：on the desk, on the second floor, on Main Street, on page 5",
                            "on Friday / on the second floor / on the table",
                        ],
                        [
                            "at",
                            "零维精确坐标点 / 触发节点",
                            "具体钟点、正午午夜、一天中的极短节点：at 2:30 p.m., at noon, at midnight, at lunchtime",
                            "出入口、站点、具体门牌点、机构功能点：at the entrance, at the bus stop, at the clinic, at 18 Park Road",
                            "at 2:30 p.m. / at noon / at the entrance",
                        ],
                    ],
                ),
            },
            {
                "title": "时长 vs 窗口 vs 截止线矩阵（for / during / by / until）",
                "body": "另一组极易混用的介词决定动作“持续多久”还是“最晚何时结束”。先问自己：后面接的是数字时长、事件名称，还是一个截止时间点？",
                "media": make_media(
                    "table",
                    headers=["介词", "逻辑角色", "后接典型成分", "标准例句", "常见误用纠偏"],
                    rows=[
                        ["for", "持续时长（回答 How long）", "时间长度短语：for two hours, for three days, for a week", "The workshop will run for two hours.", "不能接事件名词（不说 for the meeting 表“会议期间”）"],
                        ["during", "事件窗口（回答 When）", "带限定词的事件名词：during the break, during the talk, during summer", "Nobody checked phones during the discussion.", "不接具体数字时长（不说 during two hours）"],
                        ["by", "最晚截止点（no later than）", "时间点：by Friday, by 7:45 p.m., by tomorrow", "Please upload your notes by Thursday evening.", "动作在截止前完成即可，不表示一直做到那一刻"],
                        ["until", "状态持续终点（up to）", "时间点或时间从句：until 5:30 p.m., until noon, until I return", "The study room stays open until 5:30 p.m.", "不与瞬间结束动词连用（不说 submit it until Friday）"],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "弱例 vs 强例：从介词乱拼到坐标清晰",
            "weak": "Our study group will meet at Friday in the entrance of Room 3 during two hours. Please finish the form until Thursday afternoon.",
            "strong": "Our study group will meet on Friday in Room 3, and I will wait at the entrance at 2:00 p.m. We will work for two hours, so please submit the form by Thursday afternoon.",
            "shifts": [
                "at Friday → on Friday：星期几对应日历中的某一天平面，固定用 on。",
                "in the entrance of Room 3 → in Room 3 / at the entrance：Room 3 是封闭室内空间用 in Room 3；entrance 是集合坐标点用 at the entrance。",
                "during two hours → for two hours：two hours 是数量化的时间长度，用 for；during 只接事件名词。",
                "finish ... until Thursday → submit ... by Thursday：“周四前交表”指截止期限，用 by；until 用于持续到某刻的状态。",
            ],
        },
        demo={
            "material": _U2_DEMO_TEXT,
            "media": make_media("tts", text=_U2_DEMO_TEXT, lang="en-US"),
            "steps": (
                "① 空间三层精准落位：in Room 3（封闭房间）、on the second floor（楼层平面）、at the main entrance（集合点）、on the side table（桌面）。\n"
                "② 时间三层依次收窄：on Friday（星期）→ in the morning / afternoon（大时段）→ at 2:15 p.m. / at 2:30 p.m.（精确钟点）。\n"
                "③ 时长与窗口分开：for two hours 回答“讲多久”，during the group discussion 回答“在哪场活动中”。\n"
                "④ 截止与持续分开：upload your notes by Thursday evening（周四晚前提交完毕）vs stays open until 5:30 p.m.（一直开放到五点半）。"
            ),
            "pitfall": "看到时间就乱用 in（in Friday），把房间写成 on Room 3，或把“在……之前交卷”写成 until Thursday。",
        },
        guided_practice=[
            make_guided(
                "en02-g1",
                "按“星期—钟点—房间”顺序补全介词（请输入选项序号 0 / 1 / 2 / 3）：\n\"The reading club meets ___ Friday ___ 9:30 a.m. ___ Room 3 on the second floor.\"",
                "星期几用 on，钟点用 at，封闭房间（Room 3）用 in。",
                "对照三维矩阵表：on Friday / at 9:30 a.m. / in Room 3。",
                "正确答案是 1（on / at / in）。Room 3 为封闭教室容器，此处标准搭配为 in Room 3；星期用 on，时刻用 at。",
                skill_ids=["english.s0.preposition", "english.s0.spatial_frame"],
                kind="choice",
                options=[
                    "in / on / at",
                    "on / at / in",
                    "at / in / on",
                    "on / in / at",
                ],
                answer=1,
                auto_check=make_auto_check("choice", answer=1),
            ),
            make_guided(
                "en02-g2",
                "区分事件窗口与数字时长（请输入选项序号 0 / 1 / 2 / 3）：\n\"We stayed silent ___ the exam and discussed our answers ___ twenty minutes afterward.\"",
                "the exam 是带限定词的事件名词；twenty minutes 是具体时间长度。",
                "事件用 during，时间长度用 for。",
                "正确答案是 2（during / for）。记住口诀：during + 事件，for + 时长数字。",
                skill_ids=["english.s0.time_boundary"],
                kind="choice",
                options=[
                    "for / during",
                    "until / during",
                    "during / for",
                    "by / for",
                ],
                answer=2,
                auto_check=make_auto_check("choice", answer=2),
            ),
            make_guided(
                "en02-g3",
                "区分持续终点与最晚截止（请输入选项序号 0 / 1 / 2 / 3）：\n\"The lab stays open ___ 8:00 p.m., so please return the keys ___ 7:45 p.m. at the latest.\"",
                "stays open（保持开放）是持续状态；return the keys（归还钥匙）是有最晚期限的瞬间动作。",
                "持续状态用 until，最晚截止点（at the latest）用 by。",
                "正确答案是 0（until / by）。实验室持续开到八点用 until 8:00 p.m.；最迟七点四十五还钥匙用 by 7:45 p.m.。",
                skill_ids=["english.s0.preposition", "english.s0.time_boundary"],
                kind="choice",
                options=[
                    "until / by",
                    "by / until",
                    "for / until",
                    "during / by",
                ],
                answer=0,
                auto_check=make_auto_check("choice", answer=0),
            ),
            make_guided(
                "en02-g4",
                "听下方音频，逐词听写完整英文句子（只输入听到的英文句子）。",
                "注意句子里的三个空间/时间介词：at the entrance、at noon、in Room 3、for an hour。",
                "Room 3 的 Room 首字母大写，hour 开头不发音用 an。",
                "参考原文：Please wait at the entrance at noon, then we will meet in Room 3 for an hour.",
                skill_ids=["english.s0.preposition", "english.s0.spatial_frame"],
                kind="dictation",
                material="点击上方音频按钮听写句子（支持 0.8x 慢速与英音切换），根据听到的内容逐词拼写。",
                media=make_media(
                    "tts",
                    text="Please wait at the entrance at noon, then we will meet in Room 3 for an hour.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="Please wait at the entrance at noon, then we will meet in Room 3 for an hour.",
                ),
            ),
        ],
        independent_tasks=[
            make_task(
                "en02-i1",
                "english.s0.02.room3_schedule",
                "Context: You are posting an English notice for a weekly study workshop held in Room 3 on the second floor.",
                "写一段不少于 55 词的英文活动通知，清楚说明：星期与钟点（on/at）、地点（包含 in Room 3 与楼层或入口）、持续时间或活动期间规则（for/during），以及报名截止时间或场地开放终点（by/until）。",
                [
                    "不少于 55 词，通知信息完整清晰",
                    "时间与空间介词 in / on / at 使用准确（含 in Room 3）",
                    "正确区分 for/during 或 by/until 至少一组",
                ],
                "参考骨架：Our study workshop takes place on Wednesday at 3:00 p.m. in Room 3 on the second floor. Please meet at the main gate ten minutes early. We will practice for ninety minutes, and phones stay silent during the reading check. Please sign up by Tuesday, and note that the room stays open until 5:00 p.m.",
                skill_ids=["english.s0.preposition", "english.s0.time_boundary", "english.s0.spatial_frame"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["in", "on", "at"]),
                rubric_levels=make_rubric(
                    "词数不足 55 词，或出现 in Friday / on Room 3 / until 表截止等明显介词错误。",
                    "词数达标，基本时间地点介词（in/on/at）正确，至少准确使用一组时间边界介词。",
                    "三维介词与时间边界（for/during/by/until）全部精准无误，信息简洁像真实校园通知。",
                ),
            ),
            make_task(
                "en02-i2",
                "english.s0.02.dictation_deadline",
                "点击上方音频按钮听写句子（只输入听到的英文句子）。",
                "完整听写句子，重点检查 until、in Room 3 与 by Thursday 的拼写与介词边界。",
                [
                    "until four / in Room 3 / by Thursday 全部准确",
                    "连词 so 与主谓结构拼写完整",
                ],
                "参考原文：The workshop runs from two until four in Room 3, so please submit your form by Thursday.",
                skill_ids=["english.s0.preposition", "english.s0.time_boundary"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="The workshop runs from two until four in Room 3, so please submit your form by Thursday.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="The workshop runs from two until four in Room 3, so please submit your form by Thursday.",
                ),
                rubric_levels=make_rubric(
                    "混淆 until 与 by，或遗漏 Room 3 前的介词 in。",
                    "主要介词全部听出并拼对，允许极少数冠词或标点小差异。",
                    "全句逐词准确，数字、专有名词大小写及介词完全吻合。",
                ),
            ),
        ],
        delayed_retests=[
            make_task(
                "en02-r1",
                "english.s0.02.retest_clinic_notice",
                "New context: Write a short schedule notice for a campus clinic or library reading room.",
                "隔日用不少于 55 词写一则诊所或阅览室开放须知，必须同时包含 during、by、until 三个介词，并交代清楚具体的星期/钟点/房间或入口位置。",
                [
                    "不少于 55 词，逻辑连贯",
                    "准确使用 during（接事件）、by（截止点）与 until（持续终点）",
                    "in / on / at 空间与时间配对正确",
                ],
                "参考方向：The reading room on the third floor opens at 8:30 a.m. on weekdays and stays open until 9:00 p.m. Please keep quiet during study hours. If you need to reserve Room 2, submit your request at the front desk by 4:00 p.m. on Friday.",
                skill_ids=["english.s0.preposition", "english.s0.time_boundary"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["during", "by", "until"]),
                rubric_levels=make_rubric(
                    "缺少 during/by/until 中任意一个，或出现 during + 数字时长、until 表截止的误用。",
                    "词数达标且三组时间介词逻辑正确，空间时间表达基本准确。",
                    "所有介词在真实规章语境中自然克制、零误用，条理清楚。",
                ),
            ),
            make_task(
                "en02-r2",
                "english.s0.02.retest_museum_dictation",
                "点击上方音频按钮听写新语境句子（只输入听到的英文句子）。",
                "逐词听写音频内容，核对 in / until / during / on / at 五个介词。",
                [
                    "in the museum / until five / during the talk / on the bridge / at six 全部准确",
                    "过去时动词 stayed / took / met 无拼写错误",
                ],
                "参考原文：We stayed in the museum until five, took notes during the talk, and met on the bridge at six.",
                skill_ids=["english.s0.preposition", "english.s0.spatial_frame"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="We stayed in the museum until five, took notes during the talk, and met on the bridge at six.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="We stayed in the museum until five, took notes during the talk, and met on the bridge at six.",
                ),
                rubric_levels=make_rubric(
                    "遗漏或混淆两个以上介词，或核心动词过去式拼写错误。",
                    "五个介词基本全部准确，句意完整。",
                    "逐词零失误还原，兼顾过去式拼写与介词精准搭配。",
                ),
            ),
        ],
        daily_collection=[
            "收集 3 个你日常最常去的空间（如宿舍房间、图书馆楼层、校门口），用 in / on / at 各写一条真实英文定位短语。",
            "找一条英语通知或软件弹窗里的 by / until 句型，记下它为什么不能互换。",
        ],
        practice=[
            "画一张“明日三件事”时间线，刻意交替使用 at（钟点）、for（时长）、by（最晚截止）和 until（一直持续到）。",
            "朗读自己写的介词句，每读到一个 in / on / at 就手势比出“容器 / 平面 / 坐标点”来校验。",
        ],
        sources=[
            {
                "type": "reference",
                "citation": "Raymond Murphy, Essential Grammar in Use (4th ed.), Units 103–108; English Grammar in Use (5th ed.), Units 119–125",
                "note": "时间/空间介词三维隐喻与 for / during / by / until 边界对标。",
            },
            {
                "type": "reference",
                "citation": "Cambridge English B1 Preliminary Grammar Profile",
                "note": "A2 → B1 过渡期高频介词误用校验基线。",
            },
        ],
    ),
    "0.3": make_lesson(
        "0.3",
        "0.3 英文完整句骨架与标点防粘连",
        "立住英文“主语 + 限定动词”基本骨架，学会用 There be 与形式主语 It 化解 Yesterday had... 等无主句直译，并彻底消除逗号拼接（comma splice）。",
        ["english.s0.subject_verb", "english.s0.dummy_subject", "english.s0.punctuation_boundary"],
        {
            "english.s0.subject_verb": make_competency_entry("english", "accuracy"),
            "english.s0.dummy_subject": make_competency_entry("english", "transfer"),
            "english.s0.punctuation_boundary": make_competency_entry("english", "coherence"),
        },
        benchmark_ref="CEFR A2 → B1 · Michael Swan Practical English Usage (Basic Clause Structure & Punctuation) · Cambridge B1 Preliminary Writing",
        estimated_minutes=35,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：为什么英文不能写 Yesterday had a meeting 或 The bus was late, I missed the class？各怎么改？",
            "pass_hint": "能立刻用 There was... 或主语补齐化解无主句，并用句号/分号/连词拆开逗号拼接，即可直接进入独立练习。",
        },
        concept_brief=[
            {
                "title": "主谓骨架与形式主语：破除 Yesterday had... 等中式无主句",
                "body": "中文可以靠“昨天有一场会”“外面很冷”直接开句，但英文每一个陈述主句都必须有明确的主语（Subject）和带时态的限定动词（Finite Verb）。没有具体人称动作时，英文靠两个“架子主语”撑起句子：存在事物的 There be，以及指代天气、时间、距离、评价的 It。",
                "media": make_media(
                    "table",
                    headers=["中式结构漏洞", "常见错句（勿用）", "语法诊断", "地道改写方案"],
                    rows=[
                        ["时间词硬作 have 主语", "Yesterday had a meeting.", "yesterday 是时间副词，不能“拥有”会议；there have 也错", "There was a meeting yesterday. / We had a meeting yesterday."],
                        ["There have 误用", "There have four chairs here.", "存在句只能用 there is / there are / there was / there were", "There are four chairs here."],
                        ["天气/耗时缺形式主语 It", "Rain outside. / Need ten minutes.", "英文不能省主语，天气/耗时常用 It 作形式主语", "It is raining outside. / It takes ten minutes."],
                        ["形容词前漏系动词 be", "She very tired today.", "形容词 tired 不能直接当谓语动词用", "She is very tired today."],
                    ],
                ),
            },
            {
                "title": "标点防粘连：逗号拼接（Comma Splice）三种拆解法",
                "body": "中文写作习惯用逗号一路连到底，但英文里两个各自都有完整主谓的句子之间，绝不能只放一个逗号！即使加了 however / therefore，只用逗号仍然粘连。记住下面三种立即可用的安全拆法。",
                "media": make_media(
                    "table",
                    headers=["粘连病句", "为何不合格", "拆解策略", "正确改写"],
                    rows=[
                        ["The cafe was full, we sat outside.", "前后都是完整主谓句，逗号无法单独连接", "方法 1：句号分立（最稳妥）", "The cafe was full. We sat outside."],
                        ["The cafe was full, we sat outside.", "同上（注意：只加 however 仍属拼接）", "方法 2：逗号 + 并列连词（and / but / so）", "The cafe was full, so we sat outside."],
                        ["The cafe was full, we sat outside.", "同上", "方法 3：从属连词（because/although）或分号", "Because the cafe was full, we sat outside. / The cafe was full; we sat outside."],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "弱例 vs 强例：把粘连碎句重铸为完整英文句",
            "weak": "Yesterday had a big storm, the power went out, I very worried. Because my phone battery was low, so I turned off the screen.",
            "strong": "There was a heavy storm yesterday, and the power went out. I was very worried. Because my phone battery was low, I turned off the screen.",
            "shifts": [
                "Yesterday had a big storm → There was a heavy storm yesterday：时间状语不充当主语，存在事件须用 There was...。",
                "..., the power went out, I very worried → ..., and the power went out. I was very worried：用 and 与句号拆开逗号拼接，并补回系动词 was。",
                "Because ..., so ... → Because ..., I turned off ...：去掉冗余的 so，保持单句因果逻辑清晰。",
            ],
        },
        demo={
            "material": _U3_DEMO_TEXT,
            "media": make_media("tts", text=_U3_DEMO_TEXT, lang="en-US"),
            "steps": (
                "① 存在句与形式主语定位：There was a heavy storm yesterday（不说 Yesterday had...）、There were three other teams、it was hard to see、It took almost forty minutes、It is always helpful to keep...。\n"
                "② 每句必查主谓完整：My roommate was worried（补齐 be 动词 was），不说 My roommate worried 或 very worried。\n"
                "③ 句子边界检查：两套独立主谓之间要么用 , and / , so，要么用分号（She stayed calm; she wrote...）或句号断句。\n"
                "④ 从属连词防双连：Because we saved our files early, we did not lose...（不加 so）。"
            ),
            "pitfall": "一口气用三四个逗号写完一整段英文日记，或者写成 Yesterday had... / Today very cold / There have...。",
        },
        guided_practice=[
            make_guided(
                "en03-g1",
                "修改无主句与逗号拼接，选出唯一语法和标点都正确的一项（请输入选项序号 0 / 1 / 2 / 3）：\n原病句：\"Yesterday had a small concert near the park, many students went there.\"",
                "先去掉 Yesterday had 和 There had，再检查两个完整小句之间不能只用逗号。",
                "存在事件用 There was... yesterday，并用 , and 或句号连接下一句。",
                "正确答案是 2（There was a small concert near the park yesterday, and many students went there.）。0 保留了错译 Yesterday had；1 错用 There had；3 错用 In yesterday。",
                skill_ids=["english.s0.subject_verb", "english.s0.dummy_subject"],
                kind="choice",
                options=[
                    "Yesterday had a small concert near the park, so many students went there.",
                    "There had a small concert near the park yesterday. Many students went there.",
                    "There was a small concert near the park yesterday, and many students went there.",
                    "In yesterday was a small concert near the park, many students went there.",
                ],
                answer=2,
                auto_check=make_auto_check("choice", answer=2),
            ),
            make_guided(
                "en03-g2",
                "选出正确补全形式主语 It 与系动词的一句（请输入选项序号 0 / 1 / 2 / 3）：\n原残句：\"Rain outside, so very hard to hear your voice.\"",
                "下雨与“很难听清”在英文里都要用形式主语 It 领起。",
                "前半句用 It is raining，后半句用 it is very hard to hear...。",
                "正确答案是 1（It is raining outside, so it is very hard to hear your voice.）。0 漏了第二个 it 且 Today rains 不自然；2、3 均有缺主语或错用 There rains。",
                skill_ids=["english.s0.dummy_subject", "english.s0.subject_verb"],
                kind="choice",
                options=[
                    "Today rains outside, so is very hard to hear your voice.",
                    "It is raining outside, so it is very hard to hear your voice.",
                    "Outside raining now, that is very hard to hear your voice.",
                    "There rains outside, and very hard to hear your voice.",
                ],
                answer=1,
                auto_check=make_auto_check("choice", answer=1),
            ),
            make_guided(
                "en03-g3",
                "哪一项真正修好了下面的逗号拼接（comma splice）？（请输入选项序号 0 / 1 / 2 / 3）\n原病句：\"The train arrived late, I missed the opening talk.\"",
                "注意：because 与 so 不能连用；however 只是副词，只用逗号仍然粘连。",
                "用并列连词 so、分号或句号直接连接两个独立句子。",
                "正确答案是 3（The train arrived late, so I missed the opening talk.）。0 仍为逗号拼接；1 犯了 because...so 双连；2 里的 however 不是连词，逗号后仍粘连。",
                skill_ids=["english.s0.punctuation_boundary"],
                kind="choice",
                options=[
                    "The train arrived late, I missed the opening talk.",
                    "Because the train arrived late, so I missed the opening talk.",
                    "The train arrived late, however I missed the opening talk.",
                    "The train arrived late, so I missed the opening talk.",
                ],
                answer=3,
                auto_check=make_auto_check("choice", answer=3),
            ),
            make_guided(
                "en03-g4",
                "听下方音频，逐词听写完整英文句子（只输入听到的英文句子）。",
                "注意听出形式主语搭配：There was... 与 it took twenty minutes...。",
                "中间用逗号加 and 连接两个独立分句。",
                "参考原文：There was a quiet meeting yesterday, and it took twenty minutes to check the plan.",
                skill_ids=["english.s0.dummy_subject", "english.s0.punctuation_boundary"],
                kind="dictation",
                material="点击上方音频按钮听写句子（支持 0.8x 慢速与英音切换），根据听到的内容逐词拼写。",
                media=make_media(
                    "tts",
                    text="There was a quiet meeting yesterday, and it took twenty minutes to check the plan.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="There was a quiet meeting yesterday, and it took twenty minutes to check the plan.",
                ),
            ),
        ],
        independent_tasks=[
            make_task(
                "en03-i1",
                "english.s0.03.library_powercut",
                "Draft to fix & expand: \"Yesterday had a big rain, the bus late, I very wet, I arrived home at nine.\"",
                "改写并扩写上面这则充满语病的草稿成一段不少于 55 词的完整英文叙事：消除 Yesterday had、缺 be 动词和逗号拼接，至少使用一次 There was/were 与一次形式主语 It（如 It took / It was...）。",
                [
                    "不少于 55 词，完全消除原草稿的无主句、缺 be 与逗号拼接",
                    "正确运用 There was/were 与形式主语 It",
                    "句间标点（句号、分号或 , so / , and）全部合规",
                ],
                "参考方向：There was heavy rain yesterday evening, and the bus arrived late. Because I forgot my umbrella, I was completely wet. It took me nearly an hour to get across town, so I did not reach home until nine. After I took a warm shower, it felt much better to sit down with hot tea.",
                skill_ids=["english.s0.subject_verb", "english.s0.dummy_subject", "english.s0.punctuation_boundary"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["there", "it"], optional_keywords=["so"]),
                rubric_levels=make_rubric(
                    "仍保留 Yesterday had / There have / 缺 be 动词，或存在逗号拼接及 because...so 错误。",
                    "所有原病句均已修复，正确使用 There 与 It 骨架，词数达标。",
                    "改写自然流畅且扩展细节充实，句界标点多种多样（句号/连词/从句）且零粘连。",
                ),
            ),
            make_task(
                "en03-i2",
                "english.s0.03.dictation_boundary",
                "点击上方音频按钮听写两句英文（只输入听到的英文句子）。",
                "逐词听写音频里的两句话，注意句号断句与 There were 的复数一致。",
                [
                    "It was cold... 与 There were four chairs... 主谓完整",
                    "两句之间的断句与标点清晰准确",
                ],
                "参考原文：It was cold this morning, so we stayed indoors. There were four chairs around the table.",
                skill_ids=["english.s0.subject_verb", "english.s0.dummy_subject"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="It was cold this morning, so we stayed indoors. There were four chairs around the table.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="It was cold this morning, so we stayed indoors. There were four chairs around the table.",
                ),
                rubric_levels=make_rubric(
                    "漏掉 It was 或将 There were 听写成 There have/was。",
                    "两句骨架与主要词汇准确，仅存在轻微标点或拼写小误差。",
                    "逐词零失误还原，主谓一致与标点边界完全正确。",
                ),
            ),
        ],
        delayed_retests=[
            make_task(
                "en03-r1",
                "english.s0.03.retest_club_report",
                "New context: Report an unexpected change yesterday (a room change, delayed event, or sudden weather shift).",
                "隔日用不少于 55 词写一段“昨日突发小插曲”简报，必须包含至少一处 There was/were、一处形式主语 It，以及至少一个因为/所以关系（禁止 comma splice 与 because...so）。",
                [
                    "不少于 55 词，句句主谓完整",
                    "正确包含 There was/were 与 It 形式主语",
                    "逗号只作停顿不粘连独立分句，因果不双连",
                ],
                "参考方向：There was a sudden schedule change before yesterday's club meeting because the projector in Room 2 stopped working. It was noisy in the corridor, so we moved upstairs to a quieter corner. It took ten minutes to set up the chairs, and everyone still finished the discussion on time.",
                skill_ids=["english.s0.subject_verb", "english.s0.punctuation_boundary"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["there", "it"], optional_keywords=["because"]),
                rubric_levels=make_rubric(
                    "词数不足，或出现 comma splice、because...so、Yesterday had 等结构性错误。",
                    "主谓完整，正确用出 There / It 与合规因果连接，标点无粘连。",
                    "句式长短搭配自然，标点边界干净利落，无任何中式句法残留。",
                ),
            ),
            make_task(
                "en03-r2",
                "english.s0.03.retest_weather_dictation",
                "点击上方音频按钮听写新语境句子（只输入听到的英文句子）。",
                "逐词听写音频里的两句话，重点核对 There was heavy snow 与 It took an hour。",
                [
                    "There was heavy snow / It took an hour 拼写准确",
                    "两句主谓与时态一致",
                ],
                "参考原文：There was heavy snow last night. It took an hour to clear the steps before we left.",
                skill_ids=["english.s0.dummy_subject", "english.s0.punctuation_boundary"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="There was heavy snow last night. It took an hour to clear the steps before we left.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="There was heavy snow last night. It took an hour to clear the steps before we left.",
                ),
                rubric_levels=make_rubric(
                    "漏掉形式主语 It 或存在句 There was，或混淆 hour 前的不定冠词 an。",
                    "核心句架与词汇全部正确，允许极个别功能词小错。",
                    "全句逐词准确，冠词 an hour 与过去式 took 零误差。",
                ),
            ),
        ],
        daily_collection=[
            "每次写完英文段落后做一次“逗号扫描”：逐个检查每个逗号前后是否各有一套完整主谓，若是，立刻改为句号或补上并列连词。",
            "收集 3 个高频 It 句型（It is important to... / It takes twenty minutes to... / It is warm today）贴在常看处。",
        ],
        practice=[
            "把自己聊天记录里想发的一段中文动态口译成 4 句英文，刻意要求第 1 句用 There was/is，第 2 句用 It，第 3–4 句用句号或 , so 断开。",
            "拿手机语音输入读出自己写的句子，检查断句停顿是不是自然落在句号和连词前，而不是一串碎逗号。",
        ],
        sources=[
            {
                "type": "reference",
                "citation": "Michael Swan, Practical English Usage (4th ed.), Clause Structure, Dummy Subjects & Punctuation",
                "note": "英文陈述句主谓完整性、形式主语 It/There 及 comma splice 判定标准。",
            },
            {
                "type": "reference",
                "citation": "Cambridge B1 Preliminary Writing Assessment Scale",
                "note": "基础句法控制与标点边界评估规范。",
            },
        ],
    ),
    "0.4": make_lesson(
        "0.4",
        "0.4 冠词与可数/不可数名词：a / an / the / 零冠词",
        "掌握 a / an / the / 零冠词在语篇中的指代推进规律（首次泛指 → 再次特指），并牢记 advice、information、furniture、news、luggage、knowledge 等不可数名词的计量方式。",
        ["english.s0.article", "english.s0.countability", "english.s0.reference_tracking"],
        {
            "english.s0.article": make_competency_entry("english", "accuracy"),
            "english.s0.countability": make_competency_entry("english", "comprehension"),
            "english.s0.reference_tracking": make_competency_entry("english", "coherence"),
        },
        benchmark_ref="CEFR A2 → B1 · Murphy English Grammar in Use (Units 69–78) · Michael Swan Practical English Usage (Articles & Countability)",
        estimated_minutes=40,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：为什么故事开头写 a picture in a book，下一段立刻变成 In the book 与 the drawing？又为什么不能说 an advice 或 two furnitures？",
            "pass_hint": "能解释“首次引入 vs 回指特指”以及不可数名词的计量结构（a piece of / some），即可快速过一遍卡片进入实战。",
        },
        concept_brief=[
            {
                "title": "四分法冠词决策表：a / an / the / 零冠词（Ø）",
                "body": "英文里的可数单数名词极少“裸奔”。选冠词先问两个问题：① 这个名词可数吗、是单数吗？② 听者/读者现在知道我说的是哪一个吗？如果不知道（新引入），单数可数用 a/an；如果已经提到过或双方共知，用 the；如果是复数或不可数名词表泛指，则用零冠词。",
                "media": make_media(
                    "table",
                    headers=["冠词形式", "使用条件", "发音/拼写细节", "语篇推进示范（首次 → 回指）"],
                    rows=[
                        ["a / an", "单数可数名词，首次提及或泛指“某一个”", "看读音首音素：a university (/j/), an hour (哑音 h), an elephant", "I saw a magnificent picture in a book. / a boa constrictor"],
                        ["the", "前文已提（回指）、双方共知或被后置定语限定", "可接单数、复数或不可数名词", "In the book it said... / the book her sister was reading / the drawing"],
                        ["零冠词 (Ø)", "复数名词表泛指类属、不可数名词泛指、抽象概念", "不可加 a/an，不可数名词也不能加 -s", "Boa constrictors swallow prey whole. / after some work"],
                    ],
                ),
            },
            {
                "title": "六大高频“易误数”不可数名词清单",
                "body": "下面六个词在中文里常带“一条/一件/一点”，但在英文里统统属于不可数名词：既不能直接加 a/an，也不能在词尾加 -s！需要计量时用 a piece of / some / much / a lot of。",
                "media": make_media(
                    "table",
                    headers=["不可数名词", "常见错写（严禁）", "正确搭配/计量形式", "地道例句"],
                    rows=[
                        ["advice", "an advice / advices", "a piece of advice / some advice", "She gave me some practical advice."],
                        ["information", "an information / informations", "a piece of information / clear information", "We need more information about the trip."],
                        ["furniture", "a furniture / furnitures", "a piece of furniture / new furniture", "They bought new furniture for the study."],
                        ["news", "a news / many news", "a piece of news / good news（动词用单数 is）", "The news is encouraging today."],
                        ["luggage", "a luggage / two luggages", "two pieces of luggage / heavy luggage", "Leave your heavy luggage near the door."],
                        ["knowledge", "learn knowledges / a knowledge", "gain knowledge / build knowledge", "Reading builds knowledge over time."],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "弱例 vs 强例：冠词链条与不可数名词纠偏",
            "weak": "I asked teacher for an advice about moving. I have many luggages and want to buy some new furnitures, because the room only has old chair.",
            "strong": "I asked the teacher for some advice about moving. I have heavy luggage and want to buy some new furniture, because the room only has an old chair.",
            "shifts": [
                "asked teacher → asked the teacher：单数可数名词 teacher 不能裸奔，指双方明确的老师应加 the。",
                "an advice → some advice：advice 不可数，不能接 an 或加 -s。",
                "many luggages / furnitures → heavy luggage / new furniture：luggage 与 furniture 均为不可数集合名词，绝不加 -s。",
                "old chair → an old chair：首次引入单数可数名词，且 old 以元音音素开头，用 an。",
            ],
        },
        demo={
            "source_citation": make_citation(
                author="Antoine de Saint-Exupéry",
                work="The Little Prince",
                edition="trans. Katherine Woods (1943), Chapter 1",
                note="经典英文译本节选（161 词），示范 a/an → the 冠词追踪与不可数/复数零冠词",
            ),
            "material": _U4_DEMO_TEXT,
            "media": make_media("tts", text=_U4_DEMO_TEXT, lang="en-US"),
            "steps": (
                "① 追踪首次提及（a/an）→ 再次回指（the）：开头是 in a book（某本书）与 a picture（一幅画）；随后立刻切到 the drawing（上面那幅画）与 In the book（刚才那本书里）。\n"
                "② 看泛指类属（Ø 零冠词）：单数引入用 a boa constrictor（一条蟒蛇），到书里讲动物习性时变成复数零冠词 Boa constrictors（蟒蛇这一类动物）。\n"
                "③ 看不可数名词与首音素：some work（work 作“功课/工夫”时不可数，用 some 不加 -s）；an animal / an elephant（元音音素开头用 an）；a colored pencil / a hat（辅音开头用 a）。\n"
                "④ 读者视角的特指：the grown-ups（叙述者心里明确指代的“大人们”世界）。"
            ),
            "pitfall": "在复述故事时忘记把第二次出现的物品从 a 切换到 the，或给 advice / information / furniture / luggage / news / knowledge 加上复数 -s。",
        },
        guided_practice=[
            make_guided(
                "en04-g1",
                "追踪“首次引入 → 回指特指”与元音音素，补全四个冠词（请输入选项序号 0 / 1 / 2 / 3）：\n\"First I spotted ___ small cafe near the station. Inside ___ cafe, I bought ___ apple and sat by ___ window.\"",
                "第一次提到小咖啡馆用 a，第二句回到同一家店改用 the；apple 元音开头用 an。",
                "window 指这家咖啡馆里双方共知的窗边位置，用 the。",
                "正确答案是 2（a / the / an / the）。这就是英文最核心的冠词推进链：a cafe → the cafe。",
                skill_ids=["english.s0.article", "english.s0.reference_tracking"],
                kind="choice",
                options=[
                    "the / a / a / the",
                    "a / a / an / a",
                    "a / the / an / the",
                    "Ø / the / an / Ø",
                ],
                answer=2,
                auto_check=make_auto_check("choice", answer=2),
            ),
            make_guided(
                "en04-g2",
                "选出不可数名词搭配完全正确的一项（请输入选项序号 0 / 1 / 2 / 3）：\n\"Before the trip, our guide shared ___ helpful ___ and helped us store two pieces of ___.\"",
                "advice、information、luggage 都是不可数名词，不能加 -s，也不能直接接 a/an 或 many。",
                "用 some advice 与 two pieces of luggage。",
                "正确答案是 1（some / advice / luggage）。0、2、3 都在不可数名词上误用了 an、many 或复数 -s。",
                skill_ids=["english.s0.countability"],
                kind="choice",
                options=[
                    "an / advices / luggages",
                    "some / advice / luggage",
                    "many / information / luggage",
                    "a / information / luggages",
                ],
                answer=1,
                auto_check=make_auto_check("choice", answer=1),
            ),
            make_guided(
                "en04-g3",
                "以下哪一句话完全符合不可数名词与主谓一致规范？（请输入选项序号 0 / 1 / 2 / 3）",
                "逐个排查：news 的谓语是单数还是复数？furniture 和 knowledge 能加 -s 吗？",
                "information 用 a piece of information 计量完全准确。",
                "正确答案是 3（This piece of information helped me make a clear plan.）。0 里的 news 须配单数动词 is；1、2 分别错把 furniture 和 knowledge 加上了复数 -s。",
                skill_ids=["english.s0.countability", "english.s0.article"],
                kind="choice",
                options=[
                    "The news about the library are very exciting.",
                    "We ordered two new furnitures for the reading corner.",
                    "She learned many knowledges from the documentary.",
                    "This piece of information helped me make a clear plan.",
                ],
                answer=3,
                auto_check=make_auto_check("choice", answer=3),
            ),
            make_guided(
                "en04-g4",
                "听下方音频，逐词听写完整英文句子（只输入听到的英文句子）。",
                "留意 advice、information、news 均无复数 -s，以及 hour 前面的 an。",
                "注意 a piece of advice、some useful information 与 an hour。",
                "参考原文：She gave me a piece of advice, some useful information, and an hour to check the news.",
                skill_ids=["english.s0.article", "english.s0.countability"],
                kind="dictation",
                material="点击上方音频按钮听写句子（支持 0.8x 慢速与英音切换），根据听到的内容逐词拼写。",
                media=make_media(
                    "tts",
                    text="She gave me a piece of advice, some useful information, and an hour to check the news.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="She gave me a piece of advice, some useful information, and an hour to check the news.",
                ),
            ),
        ],
        independent_tasks=[
            make_task(
                "en04-i1",
                "english.s0.04.moving_advice_note",
                "Context: You are moving into a small studio room. A friend gave you suggestions, and you are sorting out what the room still needs.",
                "写一段不少于 55 词的英文搬家小记：至少追踪一个物件从首次提及（a/an）到再次回指（the）的冠词转换，并正确使用至少两个本单元不可数名词（如 advice / furniture / luggage / information / news，严禁加 -s）。",
                [
                    "不少于 55 词，句意完整连贯",
                    "呈现清晰的 a/an → the 指代推进",
                    "不可数名词（advice/furniture 等）零复数误用",
                ],
                "参考骨架：Yesterday I moved into a quiet room near the park. Because the room only had a small desk, I asked my sister for some advice. She told me to buy some light furniture instead of heavy pieces. Today I carried my luggage upstairs, and I am happy with the space.",
                skill_ids=["english.s0.article", "english.s0.countability", "english.s0.reference_tracking"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["advice", "furniture", "luggage", "information", "news", "a|an", "the"], min_keyword_matches=4),
                rubric_levels=make_rubric(
                    "词数不足 55 词，或出现 advices / furnitures / luggages / informations，或单数可数名词频繁裸奔。",
                    "不可数名词使用正确，至少完成一处 a/an → the 的回指衔接，词数达标。",
                    "冠词链条清晰细腻，不可数计量自然（some / a piece of），兼具可读性与准确率。",
                ),
            ),
            make_task(
                "en04-i2",
                "english.s0.04.dictation_travel_bag",
                "点击上方音频按钮听写句子（只输入听到的英文句子）。",
                "逐词听写音频中的句子，注意 an old map → the map 的冠词转换与 information 的拼写。",
                [
                    "an old map / a drawer / the map / clear information 拼写准确",
                    "没有给 information 多加 -s",
                ],
                "参考原文：I found an old map in a drawer, and the map gave us clear information for the trip.",
                skill_ids=["english.s0.article", "english.s0.reference_tracking"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="I found an old map in a drawer, and the map gave us clear information for the trip.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="I found an old map in a drawer, and the map gave us clear information for the trip.",
                ),
                rubric_levels=make_rubric(
                    "冠词 an/a/the 漏听或混淆，或把 information 写成 informations。",
                    "核心冠词切换与主要词汇全部正确，允许极个别功能词小误差。",
                    "全句逐词零误差还原，清晰体现 a/an → the 的听辨。",
                ),
            ),
        ],
        delayed_retests=[
            make_task(
                "en04-r1",
                "english.s0.04.retest_orientation_story",
                "New context: Describe your first day visiting a new club, workshop, or course orientation.",
                "隔日用不少于 55 词的英文写一段“新生/新活动报到日”片段：包含一处“首次提及 a/an → 再次提及 the”的追踪，并正确用上 information 与 news（可附带 knowledge 或 luggage）。",
                [
                    "不少于 55 词，叙事清晰",
                    "information 与 news 拼写及数概念完全正确（news 配单数动词）",
                    "a / an / the 冠词指代推进准确",
                ],
                "参考方向：This morning I visited a reading club on campus. A volunteer at the door gave me a welcome sheet, and the sheet had clear information about weekly talks. The news about the open library hours is great, and I hope to gain more knowledge this term.",
                skill_ids=["english.s0.article", "english.s0.countability", "english.s0.reference_tracking"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["information", "news", "a|an", "the"]),
                rubric_levels=make_rubric(
                    "词数不足，或出现 informations / many news / news are / learn knowledges 等错误。",
                    "不可数名词与冠词基本准确，能够完成一次清晰的首次→回指转换。",
                    "自然流畅地把冠词推进与多个不可数名词融入真实情境，毫无生硬感。",
                ),
            ),
            make_task(
                "en04-r2",
                "english.s0.04.retest_studio_dictation",
                "点击上方音频按钮听写新语境句子（只输入听到的英文句子）。",
                "逐词听写音频内容，留意 The news is 与 the new furniture 的单数一致性。",
                [
                    "The news is good / the new furniture / the corner room 全部准确",
                    "furniture 无多余 -s，动词 is/arrived/fits 精确",
                ],
                "参考原文：The news is good because the new furniture arrived today and fits in the corner room.",
                skill_ids=["english.s0.countability", "english.s0.article"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="The news is good because the new furniture arrived today and fits in the corner room.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="The news is good because the new furniture arrived today and fits in the corner room.",
                ),
                rubric_levels=make_rubric(
                    "把 news is 听错成 are，或把 furniture 加上复数 -s。",
                    "核心不可数名词与冠词准确，句意完整。",
                    "全句逐词零失误还原。",
                ),
            ),
        ],
        daily_collection=[
            "摘抄今天读到的 1 组英语原文“a/an → the”连续句子，用不同颜色标出同一个事物是怎么从陌生变成特指的。",
            "把 advice、information、furniture、news、luggage、knowledge 六个词各配一个正确的计量词（a piece of / some）记在错题本首页。",
        ],
        practice=[
            "在书桌上随机挑 3 样东西，用英文写 3 句连续描述：第一句用 a/an 介绍它，第二句用 the 说明它此刻的位置或状态。",
            "复查自己昨天写的英文段落，圈出所有名词：逐个自问“可数单数加冠词了吗？不可数去掉 -s 了吗？”",
        ],
        sources=[
            {
                "type": "literary",
                "citation": "Antoine de Saint-Exupéry, The Little Prince, trans. Katherine Woods (1943), Chapter 1",
                "note": "示范段落原汁节选，用于展示 a/an → the 指代链条与零冠词复数/不可数用法。",
            },
            {
                "type": "reference",
                "citation": "Raymond Murphy, English Grammar in Use (5th ed.), Units 69–78; Michael Swan, Practical English Usage",
                "note": "冠词使用规则与六大高频不可数名词分类。",
            },
        ],
    ),
    "0.5": make_lesson(
        "0.5",
        "0.5 现在时态对照：一般现在时 vs 现在进行时与状态动词",
        "分清一般现在时（长期习惯、事实、状态）与现在进行时（此刻正在进行、近期暂时安排）的时间视角，并掌握 know、believe、belong、prefer、understand 等状态动词的正确句法。",
        ["english.s0.tense_aspect", "english.s0.stative_verbs", "english.s0.present_contrast"],
        {
            "english.s0.tense_aspect": make_competency_entry("english", "accuracy"),
            "english.s0.stative_verbs": make_competency_entry("english", "comprehension"),
            "english.s0.present_contrast": make_competency_entry("english", "transfer"),
        },
        benchmark_ref="CEFR A2 → B1 · Raymond Murphy Essential Grammar in Use (Units 1–8) & English Grammar in Use (Units 1–4)",
        estimated_minutes=35,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：为什么 I walk to school 和 This week I am taking the bus 都是现在范畴却用不同时态？又为什么不说 I am knowing 或 is belong to？",
            "pass_hint": "能区分“长期习惯 vs 此刻/暂时动作”，并准确用一般现在时驾驭状态动词，即可直接进入迁移任务。",
        },
        concept_brief=[
            {
                "title": "一般现在时 vs 现在进行时双轨对照表",
                "body": "中文几乎全靠时间副词区分“平时做”和“此刻正做”，英文则必须把这种时间视角写进动词形式里。先判断这件事是“常态轨道”还是“当前正在/近期暂时切换的画面”。",
                "media": make_media(
                    "table",
                    headers=["时态形式", "核心时间视角", "典型信号词", "标准例句", "常见误区"],
                    rows=[
                        [
                            "一般现在时 (do / does)",
                            "长期习惯、客观事实、固定时刻表、状态持续",
                            "usually, every day, on Mondays, always",
                            "Usually I take the train. / The museum opens at nine.",
                            "把长期习惯错写成进行时（Usually I am taking...）",
                        ],
                        [
                            "现在进行时 (am/is/are + doing)",
                            "说话此刻正在发生、近期暂时的安排或变化过程",
                            "now, right now, at the moment, this week, currently",
                            "Right now two classmates are checking slides. / This week I am working at a café.",
                            "漏掉 be 动词（They checking...）或拿一般现在时写眼前正在发生的动态",
                        ],
                    ],
                ),
            },
            {
                "title": "高频状态动词（Stative Verbs）与 belong to 纠偏表",
                "body": "有一类动词描写的不是“肉眼可见的动作”，而是头脑认知、情感偏好或归属关系。它们本身就代表持续状态，因此通常只用一般现在时，不用进行时（-ing），更不能在 belong 前面硬塞 is/are！",
                "media": make_media(
                    "table",
                    headers=["状态动词类别", "本课核心词", "正确一般现在时例句", "常见误用（严禁）"],
                    rows=[
                        ["认知与判断", "know, understand, believe, remember", "I know both of them. / I understand your point.", "I am knowing her. / I am understanding now."],
                        ["情感与偏好", "prefer, like, want, need", "I prefer quiet spaces. / She needs an hour.", "I am preferring tea. / She is needing help."],
                        ["归属与关系", "belong to, own, contain, seem", "This notebook belongs to the manager.", "This notebook is belong to... / is belonging to..."],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "弱例 vs 强例：动态切换与状态动词各就各位",
            "weak": "Look! The bus comes now, so I run to the stop. Usually I am taking the subway, and I am preferring quiet mornings. By the way, that blue umbrella is belong to Sam.",
            "strong": "Look! The bus is coming now, so I am running to the stop. Usually I take the subway, and I prefer quiet mornings. By the way, that blue umbrella belongs to Sam.",
            "shifts": [
                "Look! The bus comes ... so I run → is coming ... so I am running：Look! 提示此刻正在眼前的动态画面，须用现在进行时。",
                "Usually I am taking → Usually I take：usually 表长期日常规律，退回一般现在时。",
                "I am preferring → I prefer：prefer 属于偏好类状态动词，不用进行时。",
                "is belong to → belongs to：belong to 本身就是实义状态动词短语，绝不能加 is/are。",
            ],
        },
        demo={
            "material": _U5_DEMO_TEXT,
            "media": make_media("tts", text=_U5_DEMO_TEXT, lang="en-US"),
            "steps": (
                "① 常态轨道（一般现在时）：Usually I take the morning train and study... / I prefer quiet spaces（含习惯与偏好状态）。\n"
                "② 近期暂时切换（现在进行时）：Workers are repairing the second floor..., so I am working at a small café for a few days。\n"
                "③ 此刻眼前画面（现在进行时）：Right now, two classmates are sitting across from me, and they are checking slides。\n"
                "④ 状态动词群防线：I know both of them、I believe their topic belongs to...、I understand that it belongs to...（全部用一般现在时，belong 前不加 be，know/believe/understand 不加 -ing）。"
            ),
            "pitfall": "在状态动词上乱加 -ing（I am knowing / preferring），或把“属于”错写成 is belong to。",
        },
        guided_practice=[
            make_guided(
                "en05-g1",
                "区分“日常习惯”与“此刻临时动作”（请输入选项序号 0 / 1 / 2 / 3）：\n\"Usually Eli ___ tea in the morning, but right now he ___ coffee because he has an early shift.\"",
                "Usually 对应长期习惯（一般现在时且主语是第三人称单数 Eli）；right now 对应此刻动作（现在进行时）。",
                "第一空填 drinks，第二空填 is drinking。",
                "正确答案是 1（drinks / is drinking）。0 把习惯与此刻写反了；2、3 漏掉三单或漏掉 be 动词。",
                skill_ids=["english.s0.tense_aspect", "english.s0.present_contrast"],
                kind="choice",
                options=[
                    "is drinking / drinks",
                    "drinks / is drinking",
                    "drink / drinking",
                    "is drink / is drinking",
                ],
                answer=1,
                auto_check=make_auto_check("choice", answer=1),
            ),
            make_guided(
                "en05-g2",
                "选出三个状态动词全部正确的一组（请输入选项序号 0 / 1 / 2 / 3）：\n\"I ___ why she looks tired, and I ___ that red folder ___ to the design team.\"",
                "understand、believe、belong to 都是状态动词；主语 that red folder 为单数，且 belong 前不加 is。",
                "三空均用一般现在时：understand / believe / belongs。",
                "正确答案是 2（understand / believe / belongs）。0 犯了 am understanding、am believing 与 is belong 三连错；1、3 也误用了进行时状态词。",
                skill_ids=["english.s0.stative_verbs"],
                kind="choice",
                options=[
                    "am understanding / am believing / is belong",
                    "understand / am believing / belongs",
                    "understand / believe / belongs",
                    "am understanding / believe / is belonging",
                ],
                answer=2,
                auto_check=make_auto_check("choice", answer=2),
            ),
            make_guided(
                "en05-g3",
                "选出下列唯一完全正确的一句（请输入选项序号 0 / 1 / 2 / 3）：",
                "逐句检查 prefer、belong to、need 是否被误写成进行时或 is belong，以及 right now 是否漏掉进行时或 be 动词。",
                "prefer 用一般现在时，right now 正在阅读用 are reading。",
                "正确答案是 0（Most students prefer quiet rooms, and right now they are reading in silence.）。1 错用 are preferring 且此刻漏用进行时；2 漏了 be 动词 are；3 错用 is belong to 和 is needing。",
                skill_ids=["english.s0.tense_aspect", "english.s0.stative_verbs"],
                kind="choice",
                options=[
                    "Most students prefer quiet rooms, and right now they are reading in silence.",
                    "Most students are preferring quiet rooms, and right now they read in silence.",
                    "Most students prefer quiet rooms, and right now they reading in silence.",
                    "That blue dictionary is belong to Leo, so he is needing it today.",
                ],
                answer=0,
                auto_check=make_auto_check("choice", answer=0),
            ),
            make_guided(
                "en05-g4",
                "听下方音频，逐词听写完整英文句子（只输入听到的英文句子）。",
                "注意听出三个状态动词：understand、believe、belongs to。",
                "最后名词短语是 the tutor，notebook 为单数所以用 belongs。",
                "参考原文：I understand your plan now, and I believe this notebook belongs to the tutor.",
                skill_ids=["english.s0.stative_verbs", "english.s0.tense_aspect"],
                kind="dictation",
                material="点击上方音频按钮听写句子（支持 0.8x 慢速与英音切换），根据听到的内容逐词拼写。",
                media=make_media(
                    "tts",
                    text="I understand your plan now, and I believe this notebook belongs to the tutor.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="I understand your plan now, and I believe this notebook belongs to the tutor.",
                ),
            ),
        ],
        independent_tasks=[
            make_task(
                "en05-i1",
                "english.s0.05.routine_vs_this_week",
                "Context: Compare what you usually do on a normal weekday with what you are doing differently this week or right now.",
                "写一段不少于 55 词的英文“常态 vs 这周/此刻”对比短段：至少包含 2 处一般现在时（习惯）与 2 处现在进行时（近期或此刻动作），并自然融入至少 2 个状态动词（如 know / believe / belong to / prefer / understand，务必包含 prefer 与 belong）。",
                [
                    "不少于 55 词，清晰对比“平时习惯”与“这周/此刻变化”",
                    "一般现在时与现在进行时区分准确，进行时不漏 be 动词",
                    "状态动词（如 prefer / belong to / know 等）用一般现在时，无 is belong 误用",
                ],
                "参考骨架：Usually I study in my room at night because I prefer a quiet desk. However, this week I am working at a community library while workers paint our hallway. Right now I am writing notes beside a big window, and I know this corner belongs to everyone who arrives early.",
                skill_ids=["english.s0.tense_aspect", "english.s0.stative_verbs", "english.s0.present_contrast"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["prefer|prefers|preferred|preferring", "belong|belongs|belonged|belonging"], optional_keywords=["usually"]),
                rubric_levels=make_rubric(
                    "词数不足 55 词，或出现 am preferring / am knowing / is belong to，或进行时漏掉 be 动词。",
                    "能对照写出常态与此刻/本周差异，状态动词均用一般现在时且三单准确。",
                    "两种现在视角切换流畅自然，状态动词与动态动作各司其职，完全没有中式语法干扰。",
                ),
            ),
            make_task(
                "en05-i2",
                "english.s0.05.dictation_stative_contrast",
                "点击上方音频按钮听写句子（只输入听到的英文句子）。",
                "逐词听写音频中的对比句，留意 walks / is taking / prefers 三处动词形态。",
                [
                    "usually walks / is taking / prefers to read 全部准确",
                    "连词 but 与 because 拼写无误",
                ],
                "参考原文：She usually walks to the studio, but this week she is taking the train because she prefers to read.",
                skill_ids=["english.s0.tense_aspect", "english.s0.present_contrast"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="She usually walks to the studio, but this week she is taking the train because she prefers to read.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="She usually walks to the studio, but this week she is taking the train because she prefers to read.",
                ),
                rubric_levels=make_rubric(
                    "遗漏三单 -s（walks / prefers）或漏听 is taking 中的 is。",
                    "一般现在与进行时形态听辨正确，全句意思完整。",
                    "逐词零失误还原，兼顾三单词尾与进行时助动词。",
                ),
            ),
        ],
        delayed_retests=[
            make_task(
                "en05-r1",
                "english.s0.05.retest_study_corner",
                "New context: Describe a shared study room or workspace right now vs what people usually do there.",
                "隔日用不少于 55 词描述一个自习室或工作室的现场画面：同时写出“大家平常如何”（一般现在时）与“此刻正在发生什么”（现在进行时，含 currently），并正确用到 know 与 understand。",
                [
                    "不少于 55 词，场景画面清晰",
                    "一般现在与现在进行时对比鲜明",
                    "know 与 understand 均按状态动词用一般现在时",
                ],
                "参考方向：Students usually speak softly in this study hall because everyone needs focus. Currently, three teammates are testing a short recording at the back table, and my partner is taking notes. I know their deadline is tomorrow, so I understand why they are practicing carefully.",
                skill_ids=["english.s0.stative_verbs", "english.s0.present_contrast"],
                kind="writing",
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["know|knows|knew|known|knowing", "understand|understands|understood|understanding", "currently"]),
                rubric_levels=make_rubric(
                    "词数不足，或将 know/understand 误用成进行时，或进行时结构残缺。",
                    "词数达标，常态与进行态区分明确，状态动词全部合规。",
                    "现场动态与常态规则交织自然，三单与进行时零失误，语言地道凝练。",
                ),
            ),
            make_task(
                "en05-r2",
                "english.s0.05.retest_office_dictation",
                "点击上方音频按钮听写新语境句子（只输入听到的英文句子）。",
                "逐词听写音频中的句子，注意复数主语 these keys 后面 belong 的形式。",
                [
                    "are checking / know / these keys belong to 全部准确",
                    "没有在 belong 前误加 is/are",
                ],
                "参考原文：Right now we are checking the schedule, and I know that these keys belong to the manager.",
                skill_ids=["english.s0.tense_aspect", "english.s0.stative_verbs"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="Right now we are checking the schedule, and I know that these keys belong to the manager.",
                    lang="en-US",
                    hide_text=True,
                ),
                auto_check=make_auto_check(
                    "word_diff",
                    target="Right now we are checking the schedule, and I know that these keys belong to the manager.",
                ),
                rubric_levels=make_rubric(
                    "漏听 are checking 中的 are，或把 belong 错听写成 are belong。",
                    "主要动词形态与核心词汇准确，句意完整。",
                    "全句逐词零失误还原。",
                ),
            ),
        ],
        daily_collection=[
            "整理一张“状态动词护栏表”：把 know / believe / belong to / prefer / understand 各写一个第一人称和一个第三人称单数例句。",
            "留意英文播客或美剧里“Usually..., but this week I'm...”的真实切换，摘录一条原话。",
        ],
        practice=[
            "每天花 1 分钟做口头双轨播报：先用一般现在时说 2 句自己平时的作息，再用现在进行时说 2 句此刻正在手头做的事。",
            "把以前写过的日常计划复查一遍，专查有没有把 belong to 写成 is belong to，或把此刻动作写成光杆一般现在时。",
        ],
        sources=[
            {
                "type": "reference",
                "citation": "Raymond Murphy, Essential Grammar in Use (4th ed.), Units 1–8; English Grammar in Use (5th ed.), Units 1–4",
                "note": "一般现在时、现在进行时与状态动词分类及典型误区对标。",
            },
            {
                "type": "reference",
                "citation": "Cambridge Learner Corpus / B1 Preliminary Common Errors",
                "note": "状态动词误加 -ing 与 be belong to 高频错误诊断依据。",
            },
        ],
    ),
}
