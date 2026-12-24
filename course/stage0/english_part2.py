# -*- coding: utf-8 -*-
"""英语素养 Stage 0 后半程单元（0.6–0.10）与综合检验（0.exam）：CEFR A2 → B1 进阶桥梁。"""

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

_RUBRIC_TIMELINE = make_rubric(
    "时间锚点与时态冲突（如 ago 配现在完成、since 配时长），或高频不规则动词形态错误。",
    "封闭过去与延续至今的线索区分清楚，for/since/ago/yet/already 搭配基本准确，不规则动词无硬伤。",
    "两类时间轴切换自然，不规则动词与否定/疑问句式零失误，并能精准指出改写依据。",
)

_RUBRIC_FUTURE_MODAL = make_rubric(
    "混淆临场决定与既定安排，或误把 mustn't 当作 don't have to 造成规则理解偏差。",
    "will / be going to / 现在进行时表安排分工基本清楚，情态动词义务与建议层级大体准确。",
    "语境与时态、情态力度严丝合缝，能自如区分强制、建议与免除义务，表达地道无冗余。",
)

_RUBRIC_PRAGMATICS = make_rubric(
    "请求生硬或含糊，拒绝缺少真实可行替代方案，或朋友/职场语域混用。",
    "能清楚提出请求、礼貌拒绝并给出可行替代时间，基本区分熟人与职场口吻。",
    "语域贴合对象身份，拒绝有温度且替代方案具体可确认，时间与下一步动作零歧义。",
)

_RUBRIC_DICTATION = make_rubric(
    "漏听多个弱读虚词或缩略词（'ve / 'd / didn't / won't），或频繁丢失 -ed / -s 词尾。",
    "主干实词与关键缩略词准确听出，词尾时态与名词复数基本符合句法线索。",
    "强弱读与缩略形式全数准确还原，-ed / -s 词尾与标点完整，词级准确率高。",
)

_RUBRIC_COHESION = make_rubric(
    "仍存在 because...so / although...but 双重连接，或 it/they/this 指代对象模糊。",
    "去除了双重连接词，因果、转折与顺序词逻辑方向正确，代词有明确先行词。",
    "句间节奏紧凑，句内连词与句首副词标点准确，代词回指零歧义，段落连贯自然。",
)

_DEMO_06_TEXT = (
    "Three years ago, I left my hometown and moved to a quiet port city for my first design job. "
    "The first week felt chaotic. I took two trains with two heavy suitcases, lost my paper map at the station, "
    "and wrote my new address on the back of a receipt. On my third evening, I met my neighbor Nora in the hallway, "
    "and she lent me a kettle and a spare key. "
    "Since that autumn, life here has settled into a steady rhythm. I have lived in the same brick apartment for "
    "three years, and I have kept that first brass key on my desk as a reminder. So far, I have already visited "
    "every small bookshop in the old quarter and read dozens of local histories. However, I have not climbed the "
    "stone lighthouse on the north pier yet, because winter storms closed the path last November. "
    "Two days ago, the harbor office sent a notice that the stairs finally reopened, so Nora and I made a plan "
    "to walk up this weekend."
)

_DEMO_07_TEXT = (
    "Welcome to Saturday's community garden clean-up! Before we split into teams, please check today's schedule "
    "and safety notes. First, our tool shed opens at 8:30, and we are meeting the park ranger by the east gate "
    "at 9:00 sharp to collect extra wheelbarrows. Our team is going to clear the herb beds and repaint the wooden "
    "benches before noon. Look at those dark clouds over the hill—it looks like it is going to rain around three, "
    "so we should finish the outdoor woodwork early. If anyone runs short of gloves, just tell me and I will grab "
    "another box from the van right away. "
    "Please keep three simple rules in mind. Everyone must wear closed shoes near the gravel path, and volunteers "
    "under sixteen have to stay with an adult leader. You must not leave sharp shears on the grass. On the other "
    "hand, you do not have to bring your own lunch or tools, because the neighborhood café will drop off hot soup "
    "at twelve. Could two people help me carry the water jugs now?"
)

_DEMO_08_TEXT = (
    "Lena: Hi Mark, do you have a minute to check Tuesday's workshop slides and printing timeline?\n"
    "Mark: Sure, Lena. What's going on with the schedule?\n"
    "Lena: Could we push our 10:00 a.m. review back by two hours? I'm waiting for final print samples from the "
    "vendor, and the courier won't arrive at our reception desk until 11:15.\n"
    "Mark: I'm afraid I can't meet at noon because I have a client call from 12:00 to 1:30. Could we do 2:30 p.m. "
    "in Room B instead?\n"
    "Lena: 2:30 p.m. works well for me. That extra window will also give me enough time to label the color swatches "
    "before we sit down together.\n"
    "Mark: Great. Also, would you mind sending me the updated cost table before 2:00 so I can skim the numbers "
    "beforehand?\n"
    "Lena: No problem at all. I'll upload the sheet to our shared folder by 1:45 and drop you a quick message "
    "once it's ready.\n"
    "Mark: Perfect—2:30 in Room B is confirmed then. Thanks a lot for letting me know early."
)

_DEMO_09_TEXT = (
    "Hi Sam, it's Maya. Thanks for checking the inventory sheet this morning. I've already packed the box of "
    "notebooks for the workshop, and I'd like to drop it off at the front hall before five. Unfortunately, the "
    "print shop didn't call me back about the posters, so we won't have the large signs for the entrance tonight. "
    "Can you check if there's a spare marker on the shelf? We'll need a couple of dark pens for the sign-in desk, "
    "and we'd better test the projector early. Last week, the speaker's laptop stopped working right before the talk, "
    "and nobody noticed the loose cable for ten minutes. "
    "I've sent you a list of the three volunteers for Saturday morning. Two of them arrived early last time, and "
    "they've helped with chairs and water bottles before. Please text me once you've locked the storage room—I'll "
    "bring hot coffee and cups for everyone tomorrow morning, so nobody needs to stop at the café."
)

_DEMO_10_TEXT = (
    "Modern English prose often grows vague because writers rely on ready-made phrases instead of choosing words "
    "that fit their exact meaning. When someone uses a tired expression, the sentence sounds busy; however, it "
    "actually hides the real picture from the reader. First, a careless writer grabs a long abstract noun rather "
    "than a concrete verb. Then, they pad the sentence with extra connectors so the gap in thought looks smaller. "
    "In the end, this habit weakens both clarity and honesty, and readers quickly lose interest. "
    "Although clear writing takes more effort at the start, it saves the reader from guessing what the writer "
    "meant. For instance, if you drop unnecessary words, your main claim stands out at once, since nothing extra "
    "stands in the way. Meanwhile, keeping each pronoun tied to a single clear noun ensures that readers never lose "
    "the thread. Simple language is not childish; on the contrary, it forces you to test whether a thought truly "
    "makes sense before you put it on the page. As a result, plain wording becomes a reliable defense against "
    "sloppy thinking."
)

_EXAM_READING_TEXT = (
    "Every second Saturday, volunteers at the Elm Street Repair Café open their doors to neighbors with broken "
    "lamps, loose chair legs, and torn jackets. The project started four years ago in a borrowed garage, and it "
    "has grown steadily since 2022. When the founders began, they only had two toolboxes, a kettle, and a folding "
    "table. Since then, more than thirty local mechanics, tailors, and retired teachers have joined the roster, "
    "and many visitors now return each month to help greet newcomers. "
    "Visitors do not have to pay for repairs, although many people leave a small donation for spare parts and tea. "
    "However, visitors must stay at the table while a volunteer works on their item, because the café aims to "
    "share practical skills rather than act as a free drop-off shop. First, a host greets each guest and writes "
    "down the problem on a yellow card. Then, the guest waits in the reading corner until a specialist calls "
    "their name. Next month, the organizers are going to add a sewing station for winter coats, and they are "
    "meeting the library director on Wednesday to confirm extra floor space. As a result, the café will soon "
    "help twice as many families every weekend without losing its calm, friendly pace."
)


ENGLISH_UNITS_6_TO_10: dict[str, dict] = {
    "0.6": make_lesson(
        "0.6",
        "过去与经验时间轴：一般过去与现在完成",
        "区分已结束的过去时间点与延续至今的经验时间轴，准确搭配 for / since / ago / yet / already 与高频不规则动词。",
        [
            "english.s0.past_timeline",
            "english.s0.present_perfect",
            "english.s0.irregular_verbs",
        ],
        {
            "english.s0.past_timeline": make_competency_entry("english", "comprehension"),
            "english.s0.present_perfect": make_competency_entry("english", "accuracy"),
            "english.s0.irregular_verbs": make_competency_entry("english", "accuracy"),
        },
        benchmark_ref="CEFR A2 → B1 · Cambridge A2 Key / B1 Preliminary · Murphy Unit 7–14 · Swan PEU §419–423",
        estimated_minutes=35,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：为什么不能说 'I live here since 2022' 或 'I have met him two days ago'？你能说出两条时间轴的区别吗？",
            "pass_hint": "能指出「封闭过去锚点用一般过去，通向现在的经验/延续用现在完成」，即可直接挑战示范与独立任务。",
        },
        concept_brief=[
            {
                "title": "一条封闭，一条通向现在：两条时间轴的分工",
                "body": (
                    "英语区分过去动作的核心不是「发生得久不久」，而是说话人心里的时间框是否已经合上。\n"
                    "• 一般过去时（Simple Past）：时间点已封闭（yesterday, last week, in 2021, three days ago）。事件留在过去，不再延伸到此刻。\n"
                    "• 现在完成时（Present Perfect: have/has + V3）：从过去某刻一路连到说话的现在（for + 一段时间, since + 过去起点, already, yet, ever, never）。\n"
                    "• 关键禁区：ago 永远只配一般过去时；for / since 表示延续到此刻时，不能只用一般现在时（如不用 I live here for three years）。"
                ),
                "media": make_media(
                    "table",
                    headers=["时间标记 / 视角", "选用时态", "自然例句", "高频避坑"],
                    rows=[
                        ["... ago / yesterday / in 2022", "一般过去时 (V2)", "We moved here two years ago.", "不可写成 We have moved two years ago."],
                        ["for + 一段时间（延续至今）", "现在完成时 (have/has + V3)", "She has taught here for five years.", "不可省略 have/has 只写 She teaches here for..."],
                        ["since + 过去起点/从句", "现在完成时 + since + 一般过去", "I have known Leo since we met at camp.", "since 后不跟一段时间（不说 since two years）。"],
                        ["already（肯定）/ yet（否定·疑问）", "现在完成时", "He has already left. / Has the mail arrived yet?", "yet 常放句末；肯定句多用 already。"],
                    ],
                ),
            },
            {
                "title": "高频不规则动词三态与 been / gone 辨析",
                "body": (
                    "A2→B1 阶段最常在口语和书面里露怯的不是生僻词，而是最高频的不规则动词把 V2（过去式）和 V3（过去分词）混用。\n"
                    "同时注意去向表达：has gone to 强调「人还在路上或已在彼处，尚未回来」；has been to 强调「曾去过某地（现已回来）」。"
                ),
                "media": make_media(
                    "table",
                    headers=["原形 (V1)", "过去式 (V2)", "过去分词 (V3)", "实用区分与例句"],
                    rows=[
                        ["write", "wrote", "written", "She wrote a note yesterday. / I have written three drafts."],
                        ["take", "took", "taken", "He took the early bus. / Have you taken the photo yet?"],
                        ["leave", "left", "left", "They left an hour ago. / Someone has left a key here."],
                        ["keep", "kept", "kept", "I kept the ticket. / We have kept in touch since 2020."],
                        ["forget", "forgot", "forgotten", "I forgot my umbrella. / She has never forgotten that song."],
                        ["go / be", "went / was·were", "gone / been", "Tom has gone to the bank (未回). / Tom has been to Paris twice (去过)."],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "时间轴混乱 vs 线索清楚对照",
            "weak": (
                "I live in this neighborhood since three years. Yesterday I have bought a used bike from my friend, "
                "and I already rode it to the river twice this month. Did you visit the new market yet?"
            ),
            "strong": (
                "I have lived in this neighborhood for three years. Yesterday I bought a used bike from my friend, "
                "and I have already ridden it to the river twice this month. Have you visited the new market yet?"
            ),
            "shifts": [
                "把 since three years（起点与时长混用）加上一般现在时 live，改为延续至今的 have lived ... for three years。",
                "Yesterday 是已结束的过去锚点，把 have bought 改回一般过去时 bought。",
                "this month 尚未结束且强调累计经验，用 have already ridden（ride-rode-ridden）并配合 Have you ... yet?。",
            ],
        },
        demo={
            "material": _DEMO_06_TEXT,
            "media": make_media("tts", text=_DEMO_06_TEXT, lang="en-US", hide_text=False),
            "steps": (
                "①先划出封闭过去锚点：Three years ago / The first week / On my third evening / last November / Two days ago——这些句子全部使用一般过去时（left, moved, felt, took, lost, wrote, met, lent, closed, sent, made）。\n"
                "②再看延续至今的时间线：Since that autumn / for three years / So far / yet——这些句子使用现在完成时（has settled, have lived, have kept, have already visited, have not climbed ... yet）。\n"
                "③留意同一段话里的因果衔接：为什么还没去灯塔（have not climbed ... yet）？因为去年十一月风暴封闭了小路（closed last November）。经验结果在现在，封闭动作在过去。\n"
                "④检查不规则动词：leave→left, take→took, write→wrote, meet→met, lend→lent, keep→kept（kept 兼作 V2/V3）。"
            ),
            "pitfall": "看到句中有过去事件就整段全用一般过去时，或反过来在 Two days ago 后面硬加 have sent。",
        },
        guided_practice=[
            make_guided(
                "en06-g1",
                "选择最自然的一项补全句子（输入选项字母 A、B 或 C）：\n'My uncle ___ in Chengdu since 2018, and he ___ his small studio six months ago.'",
                "前半句有 since + 过去年份，表示延续到现在的起点；后半句有 six months ago。",
                "ago 必须配一般过去时；since 2018 配现在完成时。",
                "B。has lived 对应延续至今的 since 2018；opened 对应已结束的 six months ago。",
                skill_ids=["english.s0.past_timeline", "english.s0.present_perfect"],
                kind="choice",
                options=[
                    "lived / has opened",
                    "has lived / opened",
                    "lives / opened",
                ],
                answer="B",
                auto_check=make_auto_check("choice", answer="B"),
            ),
            make_guided(
                "en06-g2",
                "选择正确的一组词完成对话（输入选项字母 A、B 或 C）：\n'— Have you returned the library books ___?\n— Not ___, because I finished the last chapter only ten minutes ___.'",
                "疑问句与否定句句末表达「还/已经」用同一个词；最后空紧跟在 ten minutes 之后。",
                "yet 用于完成时疑问与否定句末；ago 放在一段时间之后表达「……前」。",
                "C。疑问与否定均用 yet；ten minutes ago 配一般过去时 finished。",
                skill_ids=["english.s0.past_timeline", "english.s0.present_perfect"],
                kind="choice",
                options=[
                    "already / yet / before",
                    "yet / already / since",
                    "yet / yet / ago",
                ],
                answer="C",
                auto_check=make_auto_check("choice", answer="C"),
            ),
            make_guided(
                "en06-g3",
                "修正下面这句中的两处时间轴错误，并直接写出完整正确的英文句子：\n'I live in this town since 2023, and I have bought my bike two years ago.'",
                "检查 since 2023 之前的谓语，以及 two years ago 之前的谓语。",
                "把 live 改为现在完成时，把 have bought 改为一般过去时。",
                "I have lived in this town since 2023, and I bought my bike two years ago.",
                skill_ids=["english.s0.past_timeline", "english.s0.present_perfect", "english.s0.irregular_verbs"],
                kind="short_write",
                auto_check=make_auto_check(
                    "word_diff",
                    target="I have lived in this town since 2023, and I bought my bike two years ago.",
                ),
            ),
            make_guided(
                "en06-g4",
                "用 2–3 句英文（不少于 25 词）写一件你从过去坚持到现在的事（用 since 或 for），再补一件多年前或几天前完成的小事（用 ago）。",
                "第一句用 I have + V3 ... since/for ...；第二句换回一般过去时 + ... ago。",
                "检查过去分词（如 kept, written, played）是否拼对，不要在 ago 前加 have。",
                "参考思路：I have kept a daily notebook since last autumn. I bought my first fountain pen eight months ago, and I wrote thirty pages in that first month.",
                skill_ids=["english.s0.past_timeline", "english.s0.present_perfect", "english.s0.irregular_verbs"],
                kind="short_write",
                auto_check=make_auto_check("writing_check", min_words=25, keywords=["since|for", "ago"]),
            ),
        ],
        independent_tasks=[
            make_task(
                "en06-i1",
                "english.s0.06.family-a",
                (
                    "Workshop Timeline Notes:\n"
                    "• 2021: Maya join the pottery studio / make first bowl\n"
                    "• 2021 → now: teach weekend classes (since 2021)\n"
                    "• Last Tuesday: break the large kiln shelf / write an order email\n"
                    "• So far this week: already pack 12 cups / not send the box (yet)"
                ),
                "根据时间线笔记写一段 45–70 词的英文近况汇报，准确使用一般过去不规则动词与现在完成时（须自然包含 ago/last Tuesday、since 与 already/yet）。",
                [
                    "封闭过去事件全部用一般过去时且不规则动词正确（joined, made, broke, wrote）",
                    "延续与当前进度使用现在完成时（has taught since 2021, has already packed, has not sent ... yet）",
                    "无 ago 配现在完成时或 since 配一般现在时的冲突",
                ],
                (
                    "参考要点：Maya joined the pottery studio in 2021 and made her first bowl that autumn. "
                    "She has taught weekend classes there since 2021. Last Tuesday, she broke the large kiln shelf "
                    "and wrote an order email for a new one. So far this week, she has already packed twelve cups, "
                    "but she has not sent the box yet."
                ),
                skill_ids=["english.s0.past_timeline", "english.s0.present_perfect", "english.s0.irregular_verbs"],
                kind="short_write",
                rubric_levels=_RUBRIC_TIMELINE,
                auto_check=make_auto_check("writing_check", min_words=40, keywords=["since", "already|yet"]),
            ),
            make_task(
                "en06-i2",
                "english.s0.06.family-b",
                (
                    "Buggy Student Draft:\n"
                    "'I study piano for four years. Two weeks ago, I have took my Grade 3 test and buyed a new music stand. "
                    "I didn't get the paper certificate yet, so I ask my teacher about it yesterday.'"
                ),
                "找出并改写这段话中的全部时态、时间介词与不规则动词错误（40–65 词），并在最后用一句英文或中文简要说明其中两处修改原因。",
                [
                    "修正 I study ... for four years → I have studied ... for four years",
                    "修正 Two weeks ago, I have took ... and buyed → took ... and bought",
                    "修正 didn't get ... yet 与 ask ... yesterday，并说清改错逻辑",
                ],
                (
                    "参考改写：I have studied piano for four years. Two weeks ago, I took my Grade 3 test and bought a new "
                    "music stand. I have not received the paper certificate yet, so I asked my teacher about it yesterday.\n"
                    "说明：for four years 延续至今需用现在完成时；two weeks ago 与 yesterday 为封闭过去时间，改用一般过去时 took/bought/asked。"
                ),
                skill_ids=["english.s0.past_timeline", "english.s0.present_perfect", "english.s0.irregular_verbs"],
                kind="short_write",
                rubric_levels=_RUBRIC_TIMELINE,
                auto_check=make_auto_check("writing_check", min_words=35, keywords=["for", "yet"]),
            ),
        ],
        delayed_retests=[
            make_task(
                "en06-r1",
                "english.s0.06.retest-a",
                (
                    "New Context — Museum Volunteer Log:\n"
                    "• Four months ago: Ben take a tour-guide training course / meet curator Eva\n"
                    "• Four months → now: guide Saturday visitors (for four months)\n"
                    "• Already completed: write three gallery cards\n"
                    "• Still unfinished: translate the map legend (yet)"
                ),
                "隔日不看示范，用 45–70 词把这份博物馆志愿者记录写成连贯英文短段。",
                [
                    "准确写出 took, met, has guided for four months",
                    "正确运用 has already written 与 has not translated ... yet",
                    "句式完整、主谓一致",
                ],
                (
                    "参考要点：Ben took a tour-guide training course four months ago and met the curator, Eva. "
                    "He has guided Saturday visitors at the museum for four months. He has already written three "
                    "gallery cards for the front hall, though he has not translated the map legend yet."
                ),
                skill_ids=["english.s0.past_timeline", "english.s0.present_perfect", "english.s0.irregular_verbs"],
                kind="short_write",
                rubric_levels=_RUBRIC_TIMELINE,
                auto_check=make_auto_check("writing_check", min_words=40, keywords=["for", "ago"]),
            ),
            make_task(
                "en06-r2",
                "english.s0.06.retest-b",
                (
                    "New Context — Music Room Repair Note:\n"
                    "1) Leo (go) to the repair shop an hour ago; he is not back yet.\n"
                    "2) We (keep) the spare violin key in this drawer since January.\n"
                    "3) Mia (be) to that shop twice before, so she knows the owner."
                ),
                "结合语境把三条笔记扩展成一段 40–65 词的完整说明，明确体现 has gone 与 has been 的区别以及 since 的用法。",
                [
                    "第 1 条用 went + has gone to（强调人尚未回来）",
                    "第 2 条用 have kept ... since January",
                    "第 3 条用 has been to（强调去过且已回来）",
                ],
                (
                    "参考要点：Leo went to the repair shop an hour ago, and he has gone there with the broken bow, so he "
                    "has not returned yet. We have kept the spare violin key in this drawer since January. Mia has been "
                    "to that shop twice before, so she already knows the owner well."
                ),
                skill_ids=["english.s0.present_perfect", "english.s0.irregular_verbs"],
                kind="short_write",
                rubric_levels=_RUBRIC_TIMELINE,
                auto_check=make_auto_check("writing_check", min_words=35, keywords=["since"], optional_keywords=["yet"]),
            ),
        ],
        daily_collection=[
            "收集一组你最易写错的 3 个不规则动词（如 write/wrote/written），各造一个「上周做过」与「迄今已做」对照句。",
            "记录一条你在真实英文阅读里看到的 since 从句，标出主句和从句各自的时态。",
        ],
        practice=[
            "用 60 秒口头自我介绍：先说你在一件事上坚持了多久（for/since），再说你几年或几天前开始的起点（ago）。",
            "朗读示范文本中的时间词，刻意重读 ago / since / for / yet，检查句子是否落在正确的时间轴上。",
        ],
        sources=[
            make_citation("Raymond Murphy", "English Grammar in Use", "5th ed., Units 7–14", "一般过去与现在完成对照及 for/since/yet/already 语境规律"),
            make_citation("Michael Swan", "Practical English Usage", "4th ed., §419–423", "封闭过去时间与通向现在的时间框架区分及 been/gone 用法"),
        ],
    ),

    "0.7": make_lesson(
        "0.7",
        "将来表达与基础情态动词：计划、临时决定与规则边界",
        "按决定时机与确定度区分 will、be going to 与现在进行时表安排，并准确把握 can / could / should / must / have to / don't have to 的义务与许可层级。",
        [
            "english.s0.future_forms",
            "english.s0.modals_nuance",
            "english.s0.obligation_choice",
        ],
        {
            "english.s0.future_forms": make_competency_entry("english", "accuracy"),
            "english.s0.modals_nuance": make_competency_entry("english", "transfer"),
            "english.s0.obligation_choice": make_competency_entry("english", "comprehension"),
        },
        benchmark_ref="CEFR A2 → B1 · Cambridge B1 Preliminary · Murphy Unit 19–33 · Swan PEU §219–225, §358–361",
        estimated_minutes=35,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：'You mustn't pay' 和 'You don't have to pay' 意思差多少？临场主动帮忙该用 I will 还是 I am going to？",
            "pass_hint": "能准确区分「禁止 vs 不必」以及「临场决定 vs 事先打算」，即可跳过基础讲解直奔练习。",
        },
        concept_brief=[
            {
                "title": "三种常用将来表达：看「什么时候做的决定」",
                "body": (
                    "英语没有单一的「将来时」，说话人根据意图成熟度选形式：\n"
                    "• will + V：说话那一刻刚做出的决定、主动帮忙、承诺（'The phone is ringing—I'll get it.'），或基于看法的预测。\n"
                    "• be going to + V：说话前早就有的打算，或眼下已有明显迹象的推断（'Look at those clouds—it's going to rain.'）。\n"
                    "• 现在进行时（am/is/are + V-ing）表安排：已经与人约好时间或地点的个人日程（'I'm meeting Dr. Lin at 3:30 tomorrow.'）。"
                ),
                "media": make_media(
                    "table",
                    headers=["形式", "适用场景", "地道例句", "易混边界"],
                    rows=[
                        ["will + V", "临场反应、主动提议、承诺", "Wait—I'll carry that box for you.", "已约死时间地点时，比进行时略生硬。"],
                        ["be going to + V", "事先打算、眼前迹象推断", "We're going to repaint the hall next week.", "强调「有此意图」；不强调是否已订场。"],
                        ["be + V-ing (安排)", "已定时间/对象的个人日程", "I'm taking the 8:15 train to Suzhou.", "只用于可被安排的人事日程，不用于天气。"],
                    ],
                ),
            },
            {
                "title": "基础情态动词梯度：能力、建议、强制与「不必」",
                "body": (
                    "情态动词后接动词原形（不加 to，无第三人称 -s；have to 除外，需随主语变 has to / had to）。\n"
                    "最致命的高频误区在否定式：mustn't 表示「严禁做」，而 don't have to 表示「不需要做、做不做都行」。"
                ),
                "media": make_media(
                    "table",
                    headers=["情态词", "核心功能", "否定含义（关键！）", "对比示例"],
                    rows=[
                        ["can / could", "能力、许可；could 更委婉或表可能", "can't (不能/不可) / couldn't", "You can borrow two books. / Could we start at nine?"],
                        ["should", "建议、应当（非强制）", "shouldn't (最好别)", "You should back up the file before updating."],
                        ["must", "说话人强调的必须或规则", "mustn't = 禁止（绝不可）", "Visitors must sign in. / You mustn't feed the birds."],
                        ["have to", "客观条件要求的必须", "don't/doesn't have to = 不必", "I have to wear glasses. / You don't have to print it."],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "语意误踩 vs 梯度精准对照",
            "weak": (
                "Tomorrow I will meet my advisor at 10 a.m. in Room 204. The workshop is free, so you mustn't buy a ticket. "
                "Also, you must to bring a pen, and I am going to help you carry that bag right now."
            ),
            "strong": (
                "I'm meeting my advisor at 10 a.m. tomorrow in Room 204. The workshop is free, so you don't have to buy a ticket. "
                "You should bring a pen, though—and wait, I'll help you carry that bag right now."
            ),
            "shifts": [
                "已定好的个人日程（10 a.m. in Room 204）改用 I'm meeting，比 I will meet 更自然。",
                "把「禁止买票」的 mustn't 改为「不必买票」的 don't have to，避免误导对方以为不能买。",
                "去掉情态动词后多余的 to（不写 must to bring），并把眼前刚看到重包的主动帮忙改为 I'll help。",
            ],
        },
        demo={
            "material": _DEMO_07_TEXT,
            "media": make_media("tts", text=_DEMO_07_TEXT, lang="en-US", hide_text=False),
            "steps": (
                "①先分将来表达：'we are meeting the park ranger by the east gate at 9:00' 是已敲定的会面安排；'is going to clear / repaint' 是既定分工；'it is going to rain' 凭乌云迹象推断；'I will grab another box' 是现场听到缺少手套后的即时反应。\n"
                "②再看情态力度梯度：'must wear closed shoes' 与 'have to stay with an adult' 是硬性安全要求；'must not leave sharp shears' 是明令禁止；'do not have to bring your own lunch' 是贴心的免除义务；'we should finish ... early' 是基于天气的务实建议；'Could two people help...' 是客气请求。\n"
                "③检查语法形态：must / should / could / will 后全部紧跟动词原形，只有 have to 在否定和时态上借助 do not。"
            ),
            "pitfall": "把中文「你不用带……」直译成 You must not bring...，在英文里听起来像「严禁携带违禁品」。",
        },
        guided_practice=[
            make_guided(
                "en07-g1",
                "选出最贴合临场反应的选项（输入 A、B 或 C）：\n'— Oh no, I dropped all my folders on the stairs!\n— Hold on, I ___ pick them up with you.'",
                "这是看到对方东西掉落后，说话那一刻才做的决定。",
                "临场主动提议与决定用 will，不用已事先计划的 be going to 或进行时。",
                "C。I'll（I will）表达即时主动帮忙。",
                skill_ids=["english.s0.future_forms"],
                kind="choice",
                options=[
                    "am picking",
                    "am going to",
                    "will",
                ],
                answer="C",
                auto_check=make_auto_check("choice", answer="C"),
            ),
            make_guided(
                "en07-g2",
                "选出语义最准确的一项（输入 A、B 或 C）：\n'Museum entry is free on Wednesdays, so students ___ buy a ticket at the desk.'",
                "免费开放日意味着「不需要买票」，而不是「禁止买票」。",
                "区分 mustn't（禁止）与 don't have to（不必）。",
                "B。don't have to 准确表达免除义务。",
                skill_ids=["english.s0.modals_nuance", "english.s0.obligation_choice"],
                kind="choice",
                options=[
                    "mustn't",
                    "don't have to",
                    "couldn't",
                ],
                answer="B",
                auto_check=make_auto_check("choice", answer="B"),
            ),
            make_guided(
                "en07-g3",
                "根据括号提示写出完整英文句子（先陈述已约好的日程，再给出临时承诺）：\n'(already arranged: meet the dentist at four) / (spontaneous offer: call you afterward)'",
                "前半句用 I am meeting ...；后半句用 so I will call ...。",
                "注意介词 at four 与副词 afterward，保持完整主谓。",
                "I am meeting the dentist at four, so I will call you afterward.",
                skill_ids=["english.s0.future_forms"],
                kind="short_write",
                auto_check=make_auto_check(
                    "word_diff",
                    target="I am meeting the dentist at four, so I will call you afterward.",
                ),
            ),
            make_guided(
                "en07-g4",
                "写 2–3 句英文（不少于 25 词）：说明你周末打算做的一件事（用 be going to），并给同行者提一条建议（用 should）。",
                "先写 I am going to + 动词原形；再补 You/We should + 动词原形。",
                "不要写 should to 或 going to + 动词过去式。",
                "参考思路：I am going to clean my bookshelf this Sunday morning. I should sort the old magazines first so the desk stays clear.",
                skill_ids=["english.s0.future_forms", "english.s0.modals_nuance"],
                kind="short_write",
                auto_check=make_auto_check("writing_check", min_words=25, keywords=["going to", "should"]),
            ),
        ],
        independent_tasks=[
            make_task(
                "en07-i1",
                "english.s0.07.family-a",
                (
                    "Library Volunteer Brief:\n"
                    "• Fixed appointment: Meet coordinator Lin at Reception at 2:00 p.m.\n"
                    "• Planned task: Sort returned travel books onto the second-floor shelf.\n"
                    "• Hard rule: Wear the volunteer badge inside the archive.\n"
                    "• Not required: Bring your own laptop (library tablets are ready)."
                ),
                "把这份志愿服务简报写成一段 45–75 词的通知/留言，必须分别用对「已约日程」「事先计划」「强制规定」与「无需自带」四种表达。",
                [
                    "固定会面用现在进行时表安排（We are meeting... at 2:00 p.m.）",
                    "任务打算用 be going to",
                    "正确区分 must/have to（佩戴工牌）与 don't have to（不必带电脑）",
                ],
                (
                    "参考要点：We are meeting coordinator Lin at Reception at 2:00 p.m. this Saturday, and our team is "
                    "going to sort the returned travel books onto the second-floor shelf. Every volunteer has to wear a "
                    "badge inside the archive. However, you don't have to bring your own laptop, because the library "
                    "tablets are ready for check-in."
                ),
                skill_ids=["english.s0.future_forms", "english.s0.modals_nuance", "english.s0.obligation_choice"],
                kind="short_write",
                rubric_levels=_RUBRIC_FUTURE_MODAL,
                auto_check=make_auto_check("writing_check", min_words=45, keywords=["don't have to|doesn't have to", "going to"]),
            ),
            make_task(
                "en07-i2",
                "english.s0.07.family-b",
                (
                    "Friend's Message:\n"
                    "'My train leaves early tomorrow, and I'm worried I'll miss the station bus. Also, do I need to print "
                    "my paper ticket, or is the QR code enough?'"
                ),
                "给朋友写一条 40–70 词的回复：包含一个现场主动帮忙（will）、一条可行建议（should 或 could），以及对「不必打印纸质票」的明确澄清。",
                [
                    "主动承诺自然使用 will（如 I'll drive you / I'll wake up early to text you）",
                    "建议语气恰当（should / could，无 should to）",
                    "用 don't have to 明确说明无需打印",
                ],
                (
                    "参考要点：Don't worry—you don't have to print a paper ticket because the QR code works at the gate. "
                    "You should pack your bag tonight and check the platform screen early. If the station bus looks slow, "
                    "just call me and I will give you a quick ride."
                ),
                skill_ids=["english.s0.future_forms", "english.s0.modals_nuance", "english.s0.obligation_choice"],
                kind="short_write",
                rubric_levels=_RUBRIC_FUTURE_MODAL,
                auto_check=make_auto_check("writing_check", min_words=40, keywords=["will", "should|could"]),
            ),
        ],
        delayed_retests=[
            make_task(
                "en07-r1",
                "english.s0.07.retest-a",
                (
                    "New Context — Study Room Booking Rules:\n"
                    "• Mandatory: Swipe your student card within 10 minutes of your slot.\n"
                    "• Prohibited: Bring hot soup or uncovered drinks.\n"
                    "• Optional: Reserve a whiteboard marker (markers are on the desk).\n"
                    "• Your booking: Group meeting at 4:00 p.m. Friday."
                ),
                "隔日用 45–75 词写出给组员的预约提醒，准确区分 have to / mustn't / don't have to，并说明既定见面时间。",
                [
                    "必须刷卡用 have to / must；禁带汤饮用 mustn't",
                    "不必自带或预约白板笔用 don't have to",
                    "同时说清周五四点的既定碰面与临场协调（will）",
                ],
                (
                    "参考要点：We are meeting in Study Room 3 at 4:00 p.m. this Friday. Please remember we have to swipe "
                    "a student card within ten minutes, and we mustn't bring hot soup or uncovered drinks inside. You "
                    "don't have to bring whiteboard markers because there are fresh ones on the desk. I will arrive five "
                    "minutes early to unlock the door."
                ),
                skill_ids=["english.s0.future_forms", "english.s0.modals_nuance", "english.s0.obligation_choice"],
                kind="short_write",
                rubric_levels=_RUBRIC_FUTURE_MODAL,
                auto_check=make_auto_check("writing_check", min_words=45, keywords=["have to|has to", "will"]),
            ),
            make_task(
                "en07-r2",
                "english.s0.07.retest-b",
                (
                    "New Context — Weekend Picnic Prep:\n"
                    "• Plan already made: bake banana bread tonight.\n"
                    "• Fixed meetup: meet Hannah at the park gate at 11:00.\n"
                    "• Polite suggestion: ask if everyone could bring a light jacket."
                ),
                "写一条 40–70 词的小组消息，分别准确用出 be going to、现在进行时表安排以及 could/should 建议。",
                [
                    "区分事先打算（going to bake）与已定会面（am meeting）",
                    "礼貌建议用 could/should 且形式正确",
                    "信息完整无中式语法错误",
                ],
                (
                    "参考要点：I am going to bake banana bread tonight for tomorrow's picnic. I am meeting Hannah at the "
                    "park gate at 11:00, and we can grab a shady table near the pond. The breeze might pick up later, so "
                    "everyone should—or could—bring a light jacket just in case."
                ),
                skill_ids=["english.s0.future_forms", "english.s0.modals_nuance"],
                kind="short_write",
                rubric_levels=_RUBRIC_FUTURE_MODAL,
                auto_check=make_auto_check("writing_check", min_words=40, keywords=["going to", "could|should"]),
            ),
        ],
        daily_collection=[
            "摘录两条公共场所英文告示里的 mustn't 与 don't have to，写下它们如果互换会闹出什么误会。",
            "在今天的待办里挑两件事：一件写成已定日程（I'm + V-ing），一件写成意图打算（I'm going to）。",
        ],
        practice=[
            "对着房间里的三件物品做 30 秒即时反应练习：假设有人求助，立刻用 I'll... 脱口而出三个主动帮忙句。",
            "把一条生硬的中文规则（如「明天不用早到，但必须带证件」）译成情态动词对比准确的英文通知。",
        ],
        sources=[
            make_citation("Raymond Murphy", "English Grammar in Use", "5th ed., Units 19–33", "will / be going to / 现在进行时表安排与基础情态动词分工"),
            make_citation("Michael Swan", "Practical English Usage", "4th ed., §219–225, §358–361", "mustn't 与 don't have to 语义边界及将来形式选择"),
        ],
    ),

    "0.8": make_lesson(
        "0.8",
        "真实交际语用：请求、委婉拒绝、改期与语域切换",
        "在室友/朋友与同事/主管两种语域间自然切换，做到请求具体、拒绝有替代方案、改期与确认时间信息无歧义。",
        [
            "english.s0.pragmatic_request",
            "english.s0.refusal_reschedule",
            "english.s0.register_shift",
        ],
        {
            "english.s0.pragmatic_request": make_competency_entry("english", "transfer"),
            "english.s0.refusal_reschedule": make_competency_entry("english", "coherence"),
            "english.s0.register_shift": make_competency_entry("english", "transfer"),
        },
        benchmark_ref="CEFR A2 → B1 · Cambridge B1 Preliminary Speaking/Writing · Swan PEU §464–466",
        estimated_minutes=35,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：拒绝别人时，为什么只说 'I'm sorry, I'm busy' 往往让人难接话？怎样在两句话内给出得体拒绝 + 可行改期？",
            "pass_hint": "能给出「软性致歉 + 简短真实理由 + 具体替代时段 + 请求确认」四步，即可快速进入练习。",
        },
        concept_brief=[
            {
                "title": "同一件事，两套语域：室友/朋友 vs 同事/主管",
                "body": (
                    "得体不是「越长越客气」，而是语气、称呼和句子结构匹配你们的关系与请求负担。\n"
                    "• 面对室友/朋友：亲切、直白、少套话（Hey / Can you...? / Sorry, I can't... how about...?）。对熟人用过度书面套话反而显得疏远或阴阳怪气。\n"
                    "• 面对同事/主管：结构清楚、留有余地、用时间锚点减少对方来回确认的成本（Could we...? / Would you mind...? / I'm afraid... / Could we do ... instead?）。"
                ),
                "media": make_media(
                    "table",
                    headers=["交际动作", "室友 / 朋友（非正式）", "同事 / 主管（偏正式）", "避坑提醒"],
                    rows=[
                        ["发出请求", "Hey, can you keep the door shut for ten minutes?", "Could we move the review to 2:30 p.m.?", "不说 Give me this right now!"],
                        ["委婉拒绝", "Sorry, I can't tonight—I've got a late shift.", "I'm afraid I can't make noon due to a client call.", "不直接甩一句 No, impossible."],
                        ["提出替代", "How about grabbing lunch tomorrow at one?", "Could we meet at 2:30 p.m. instead, or tomorrow morning?", "不说 vague 的 maybe later。"],
                        ["收尾确认", "Cool, see you at one then!", "Confirmed for 2:30 in Room B—thanks for confirming.", "必须写清具体日子与钟点。"],
                    ],
                ),
            },
            {
                "title": "拒绝与改期四步闭环：让对话能立刻落地",
                "body": (
                    "真实沟通里最耗费精力的，是含糊其辞导致反复追问（'Maybe next week?' 'When are you free?'）。\n"
                    "把每次拒绝或改期收束为四步：① 明确回应（I'm afraid I can't... / Sorry, I won't be free...）→ "
                    "② 一句话说明客观限制（without over-apologizing）→ ③ 主动抛出 1–2 个具体替代方案（time + format）→ ④ 礼貌请对方确认（Does that work for you?）。"
                ),
            },
        ],
        exemplar_contrast={
            "title": "生硬模糊 vs 清晰得体对照",
            "weak": (
                "To Manager: Dear Sir, I am very sorry to trouble you, maybe I cannot join Friday meeting because I am busy. "
                "Let's change it to next week.\n"
                "To Roommate: Would you be so kind as to forgive me for asking if the kitchen light could be switched off?"
            ),
            "strong": (
                "To Manager: Hi Alex, I'm afraid I can't join Friday's 10:00 a.m. meeting because I have a clinic appointment. "
                "Could we move it to Monday at 10:30 a.m. or Tuesday afternoon instead?\n"
                "To Roommate: Hey Sam, could you turn off the kitchen light when you head to bed? Thanks!"
            ),
            "shifts": [
                "发给主管的消息删除过度铺垫和空洞的 next week，给出具体理由与两个可拍板的替代时段。",
                "发给室友的消息去掉过度正式套话，换成自然口语和明确动作（turn off the kitchen light，不使用 open/close the light）。",
                "双方均做到一句就能直接回复确认或微调。",
            ],
        },
        demo={
            "material": _DEMO_08_TEXT,
            "media": make_media("tts", text=_DEMO_08_TEXT, lang="en-US", hide_text=False),
            "steps": (
                "①看前两轮（Turn 1–3）：Lena 请求把 10:00 评审推迟两小时，用了具体句型 'Could we push our 10:00 review back by two hours?' 并紧跟客观原因（等供应商 11:15 送达的印刷样张）。\n"
                "②看第 4–5 轮（Turn 4–5）：Mark 拒绝中午档期，采用「温和拒绝 + 原因 + 替代时段」：'I'm afraid I can't meet at noon—I have a client call... Could we do 2:30 p.m. instead?'，Lena 立刻确认并说明新时间带来的好处。\n"
                "③看第 6–8 轮（Turn 6–8）：Mark 用 'would you mind sending...' 温和追加前置条件（2:00 前发成本表），Lena 给出具体交付节点（1:45 上传并留言），最后 Mark 用 '2:30 in Room B is confirmed then' 锁死时间与地点。"
            ),
            "pitfall": "在职场沟通里只说 'I'm busy' 却不给替代时间，或在熟人对话里堆砌 Dear Sir / I deeply apologize。",
        },
        guided_practice=[
            make_guided(
                "en08-g1",
                "主管临时请你周五下午 3 点交报告，但你要到周六早上才能整理完数据。选出最得体的职场回复（输入 A、B 或 C）：",
                "好的拒绝要同时给出真实进度限制和可落地的新交付时间。",
                "排除没有替代方案的硬拒，以及把压力全推给对方的反问。",
                "B。表达遗憾、说明原因并给出明确替代时间 Saturday at 9:30 a.m.，同时请对方确认。",
                skill_ids=["english.s0.refusal_reschedule", "english.s0.register_shift"],
                kind="choice",
                options=[
                    "No, I can't finish by Friday. You asked too late.",
                    "I'm afraid I won't have the full figures until Friday evening. Could I send the report by Saturday at 9:30 a.m. instead?",
                    "Maybe next week is better. I'm really sorry for my terrible work.",
                ],
                answer="B",
                auto_check=make_auto_check("choice", answer="B"),
            ),
            make_guided(
                "en08-g2",
                "你想请同住的室友周四晚上十点后把外放音乐调小。选出语域最自然的一句（输入 A、B 或 C）：",
                "对象是熟络的室友，需要礼貌但口语自然，不要像发公函。",
                "排除过硬祈使句，也排除过于庄重的正式书信句式。",
                "A。亲切、直接、带合理时长边界。",
                skill_ids=["english.s0.pragmatic_request", "english.s0.register_shift"],
                kind="choice",
                options=[
                    "Hey, could you lower the music a bit after 10 tonight? I have an early test tomorrow.",
                    "Turn off your noisy music right now, okay?",
                    "Dear Roommate, I would be deeply grateful if you might consider ceasing the audio playback.",
                ],
                answer="A",
                auto_check=make_auto_check("choice", answer="A"),
            ),
            make_guided(
                "en08-g3",
                "用礼貌职场语域写出「把周四的碰头会改到周五上午十点」的请求句（请精确写出以下目标改写句）：\n'提示词：Could we / move / Thursday's check-in / to / Friday at ten / instead?'",
                "使用 Could we move ... to ... instead? 句型。",
                "注意 Thursday's check-in 的所有格与句末问号。",
                "Could we move Thursday's check-in to Friday at ten instead?",
                skill_ids=["english.s0.pragmatic_request", "english.s0.refusal_reschedule"],
                kind="short_write",
                auto_check=make_auto_check(
                    "word_diff",
                    target="Could we move Thursday's check-in to Friday at ten instead?",
                ),
            ),
            make_guided(
                "en08-g4",
                "把下面这句生硬回复改写给好朋友（不少于 25 词），礼貌拒绝今晚聚餐并提出一个具体的改期替代方案：\n'I can't come tonight. Ask someone else.'",
                "开头用 Sorry，说明简短原因，然后用 How about 或 Could we 提议新时间。",
                "务必给出明确日期或钟点（不要只说 next time），须包含 sorry 与 instead。",
                "参考思路：Sorry, I can't make dinner tonight because I have to finish a lab sheet. Could we grab lunch on Saturday at one instead?",
                skill_ids=["english.s0.refusal_reschedule", "english.s0.register_shift"],
                kind="short_write",
                auto_check=make_auto_check("writing_check", min_words=25, keywords=["sorry", "instead"]),
            ),
        ],
        independent_tasks=[
            make_task(
                "en08-i1",
                "english.s0.08.family-a",
                (
                    "Dual-Register Scenario:\n"
                    "You need to reschedule a 30-minute Thursday evening talk because your internet technician is coming between 6:00 and 7:00 p.m.\n"
                    "• Recipient 1: Your close roommate/friend Leo (casual chat).\n"
                    "• Recipient 2: Your project manager Clara (work message)."
                ),
                "就同一件事分别写两条消息（每条 25–45 词，总词数 55–85 词）：一条发给好友 Leo，一条发给经理 Clara；两条都必须有清晰请求/改期理由与具体可确认的时间。",
                [
                    "两条消息语域差距一眼可辨（Hey/How about vs Hi Clara/I'm afraid/Could we）",
                    "两条都明确提到了 Thursday 与具体替代时间",
                    "语气得体，无过度道歉或生硬命令",
                ],
                (
                    "参考要点：\n"
                    "1) To Leo: Hey Leo, could we push our Thursday chat to 8:00 p.m.? The internet technician is coming "
                    "around six, so I'll be stuck waiting then. Let me know if 8:00 works!\n"
                    "2) To Clara: Hi Clara, I'm afraid I need to move our Thursday 6:30 check-in because a technician is "
                    "fixing my home internet then. Could we meet on Friday at 10:00 a.m. instead? Please let me know if that suits you."
                ),
                skill_ids=["english.s0.pragmatic_request", "english.s0.refusal_reschedule", "english.s0.register_shift"],
                kind="short_write",
                rubric_levels=_RUBRIC_PRAGMATICS,
                auto_check=make_auto_check("writing_check", min_words=50, keywords=["thursday"], optional_keywords=["could"]),
            ),
            make_task(
                "en08-i2",
                "english.s0.08.family-b",
                (
                    "Colleague's Request:\n"
                    "'Hi! Could you cover my Wednesday morning front-desk shift (9:00–12:00)? I'd really appreciate it.'"
                ),
                "你周三上午要去医院体检，无法顶班，但周四下午空闲。给同事写一段 45–75 词回复：委婉拒绝、说明原因、提出周四下午对调的替代方案并请求确认。",
                [
                    "礼貌明确拒绝周三上午（I'm afraid / Sorry, I can't cover Wednesday morning...）",
                    "替代方案真实具体（Thursday afternoon 2:00–5:00 等）",
                    "有收尾确认句，语气友善合作",
                ],
                (
                    "参考要点：Hi! I'm afraid I can't cover your Wednesday morning shift because I have a clinic "
                    "appointment from 9:00 to 11:30. However, I'm free on Thursday afternoon—could we swap shifts so I "
                    "take Thursday 2:00–5:00 instead? Please confirm by tonight if that helps!"
                ),
                skill_ids=["english.s0.refusal_reschedule", "english.s0.register_shift"],
                kind="short_write",
                rubric_levels=_RUBRIC_PRAGMATICS,
                auto_check=make_auto_check("writing_check", min_words=45, keywords=["thursday"], optional_keywords=["afraid", "sorry", "confirm"]),
            ),
        ],
        delayed_retests=[
            make_task(
                "en08-r1",
                "english.s0.08.retest-a",
                (
                    "New Context — Supervisor Email:\n"
                    "Your supervisor asks: 'Could you send the full workshop slide deck by Friday at 9:00 a.m.?'\n"
                    "Constraint: You still have one lab review on Friday morning, so the full deck will be ready at 2:00 p.m., "
                    "though you can send the outline on Thursday evening."
                ),
                "隔日用偏正式职场语域写一封 45–75 词回复：礼貌说明周五上午无法交齐终稿，提供「周四傍晚先交大纲 + 周五下午两点交终稿」的替代方案，并请主管确认。",
                [
                    "语气礼貌沉稳（如 I'm afraid / Would it work if... / Could I...）",
                    "两个交付节点（Thursday evening 与 Friday at 2:00 p.m.）无歧义",
                    "结尾有确认动作",
                ],
                (
                    "参考要点：Hi Morgan, thank you for the reminder. I'm afraid I won't be able to finish the full slide "
                    "deck by Friday at 9:00 a.m. due to a morning lab review. Would it work if I send you the outline on "
                    "Thursday evening and share the complete deck by Friday at 2:00 p.m.? Please let me know if this schedule works."
                ),
                skill_ids=["english.s0.pragmatic_request", "english.s0.refusal_reschedule", "english.s0.register_shift"],
                kind="short_write",
                rubric_levels=_RUBRIC_PRAGMATICS,
                auto_check=make_auto_check("writing_check", min_words=45, keywords=["friday"], optional_keywords=["would"]),
            ),
            make_task(
                "en08-r2",
                "english.s0.08.retest-b",
                (
                    "New Context — Friend Chat:\n"
                    "Your friend texts: 'Hey! Could you help me carry boxes to my new place this Saturday at 9 a.m.?'\n"
                    "Constraint: You have a part-time shift until 1:00 p.m., but you can come at 2:00 p.m. and bring cold drinks."
                ),
                "用轻松自然的好友语域写一条 45–70 词回复（含拒绝、周六下午两点替代方案与确认），再附一句对比说明它与上一题（r1）在用词/句式上的两处语域差异。",
                [
                    "朋友语域自然亲切（Hey / Sorry / How about...）",
                    "拒绝与 Saturday at 2:00 p.m. 方案清楚",
                    "明确指出至少两处与职场语域的差异（如称呼、缩略词、直接程度）",
                ],
                (
                    "参考要点：Hey! Sorry, I can't make 9 a.m. this Saturday because I'm working my shift until one. "
                    "How about I come over at 2:00 p.m. to help unpack and bring cold drinks? Text me if afternoon still works!\n"
                    "语域对比：给好友用了 Hey / Sorry / How about 与口语缩略 I'm/can't，而职场回复 r1 用了 I'm afraid / Would it work if 与更完整的从句。"
                ),
                skill_ids=["english.s0.refusal_reschedule", "english.s0.register_shift"],
                kind="short_write",
                rubric_levels=_RUBRIC_PRAGMATICS,
                auto_check=make_auto_check("writing_check", min_words=45, keywords=["saturday"], optional_keywords=["hey"]),
            ),
        ],
        daily_collection=[
            "从真实英文邮件或聊天记录里摘一句「拒绝 + 替代方案」，标出对方用了哪几个字让语气变温和。",
            "整理一张自己的高频「好友 vs 同事」开场白对照小卡片。",
        ],
        practice=[
            "把今天你需要拒绝或改期的一件真实小事，分别用室友口吻和同事口吻各写一遍并大声读一遍。",
            "检查自己写出的英文消息里是否出现模糊的 next week / later，全部替换成具体星期或钟点。",
        ],
        sources=[
            make_citation("Michael Swan", "Practical English Usage", "4th ed., §464–466", "请求、许可、拒绝与语域礼貌度梯度"),
            make_citation("Cambridge Assessment English", "B1 Preliminary Handbook", "Speaking & Writing", "日常交际邮件与真实情境协商标准"),
        ],
    ),

    "0.9": make_lesson(
        "0.9",
        "语音节奏与自然听写：重音、弱读、缩略与词尾音",
        "听辨英文句重音与功能词弱读（to/of/for/can），准确拼写出常见缩略形式（'ve / 'd / didn't / won't）及 -ed / -s 词尾变化。",
        [
            "english.s0.stress_weak_form",
            "english.s0.contractions_listen",
            "english.s0.inflection_endings",
        ],
        {
            "english.s0.stress_weak_form": make_competency_entry("english", "comprehension"),
            "english.s0.contractions_listen": make_competency_entry("english", "accuracy"),
            "english.s0.inflection_endings": make_competency_entry("english", "accuracy"),
        },
        benchmark_ref="CEFR A2 → B1 · Cambridge A2 Key / B1 Preliminary Listening · Underhill Sound Foundations · Swan PEU §546–556",
        estimated_minutes=35,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：为什么常速英语里 'a cup of tea' 听起来像 'a cuppa tea'，而 'didn't' 结尾的 t 常听不见？听写时怎么靠语法把它们补全？",
            "pass_hint": "能说出「功能词弱读、辅音连缀吞音，需要耳听与句法校验双管齐下」，即可直接进入训练。",
        },
        concept_brief=[
            {
                "title": "句重音与弱读：实词站出来，功能词轻滑过去",
                "body": (
                    "英语是重音计时语言：传递核心信息的实词（名词、实义动词、形容词、否定词）重读且拉长；"
                    "起连接作用的虚词（to, of, for, can）在句中几乎全部弱读成央元音 /ə/，听起来极轻极快。\n"
                    "听写时不能等「每个字母都炸响」，而要借助句法骨架反推这些必然存在的虚词。"
                ),
                "media": make_media(
                    "table",
                    headers=["词项", "强读（强调或句末）", "弱读（自然句中）", "听写易漏例句"],
                    rows=[
                        ["to", "/tuː/", "/tə/", "I'd love to join (/tə dʒɔɪn/)."],
                        ["of", "/ɒv/", "/əv/", "a list of books (/ə lɪst əv bʊks/)."],
                        ["for", "/fɔːr/", "/fər/", "booked a table for two (/fə tuː/)."],
                        ["can", "/kæn/", "/kən/", "Can you check (/kən jʊ/)?（注意：can't 必须重读！）"],
                    ],
                ),
            },
            {
                "title": "缩略词（'ve / 'd / didn't / won't）与 -ed / -s 词尾线索",
                "body": (
                    "• 缩略词：I've / we've（/v/ 音常轻擦在后词之前）、she'd / I'd（/d/ 音易被后接辅音掩盖）、didn't（中间 d 与末 t 弱化，靠否定节奏和动词原形识别）、won't（/woʊnt/，元音是双元音，区别于 want /wɑːnt/）。\n"
                    "• 词尾音：-ed 有 /t/（checked）、/d/（arrived）、/ɪd/（needed）三种读法；当后词以辅音开头（如 checked the list），-ed 常只剩短促停顿，必须靠时间词（yesterday / last week / have + V3）还原。"
                ),
                "media": make_media(
                    "table",
                    headers=["语音现象", "高频错听", "耳听 + 语法双校验线索", "标准例句"],
                    rows=[
                        ["'ve (have)", "漏成 I check", "听到轻微 /v/ 摩擦 + 动词 V3（checked/packed）", "I've packed the box."],
                        ["'d (would)", "漏成 She prefer", "prefer/rather/love 前的轻 /d/ + 主语第三人称却用原形", "She'd prefer a cup of tea."],
                        ["won't vs want", "把 won't 写成 want", "元音不同 + won't 后直接跟动词原形（不加 to）", "We won't need extra copies."],
                        ["-ed / -s 词尾", "漏写 -ed 或复数 -s", "two / three / notes / books / didn't 与过去语境校验", "He didn't notice the notes."],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "纯靠音译错听 vs 语音+句法双核对",
            "weak": (
                "I check a list books tomorrow, and we want need extra copy. "
                "Yesterday, nobody notice the loose cable."
            ),
            "strong": (
                "I've checked the list of books for tomorrow, and we won't need extra copies. "
                "Last week, nobody noticed the loose cable."
            ),
            "shifts": [
                "补回弱读虚词 the / of / for，避免名词像砖块一样直接堆在一起（list of books for tomorrow）。",
                "根据 need 原形紧跟其后，判断元音为 /oʊ/ 的词是 won't 而非 want（want 后通常要接 to need）。",
                "靠 extra（复数提示）补回 copies，靠时间词 Last week 补回 noticed 的 -ed 词尾。",
            ],
        },
        demo={
            "material": _DEMO_09_TEXT,
            "media": make_media("tts", text=_DEMO_09_TEXT, lang="en-US", hide_text=False),
            "steps": (
                "①先用 1.0x 常速听一遍全文，抓出重读实词骨架：Maya, inventory, packed, notebooks, five, print shop, didn't call, signs, marker, spare, laptop, stopped, cable, volunteers。\n"
                "②再用 0.8x 慢速核对虚词与缩略词：'I've already packed'、'box of notebooks for the workshop'、'I'd like to drop'、'didn't call'、'won't have'、'a couple of dark pens for the sign-in desk'、'Two of them arrived'。\n"
                "③最后用句法自查表扫尾：already packed 前需要 I've；Last week 后面是 stopped 与 noticed；two of them 决定 volunteers 与 chairs 必须是复数。"
            ),
            "pitfall": "听到模糊音节就跳过不写，或把 didn't 后面的动词误加 -ed（写成 didn't called）。",
        },
        guided_practice=[
            make_guided(
                "en09-g1",
                "听写训练 1：点击慢速或常速播放音频，把你听到的完整英文句子输入文本框并点击「听写逐词核对」（含 've、-ed 与弱读 for）：",
                "注意开头的主语缩略 I/We + 've，以及 booked 后面的冠词和介词 for。",
                "句尾是时间点 at seven，人数是 two。",
                "We've booked a table for two at seven.",
                skill_ids=["english.s0.stress_weak_form", "english.s0.contractions_listen", "english.s0.inflection_endings"],
                kind="dictation",
                material="音频提示：先抓重音词 booked / table / two / seven，再补全缩略与弱读小词。",
                media=make_media("tts", text="We've booked a table for two at seven.", lang="en-US", hide_text=True),
                auto_check=make_auto_check("word_diff", target="We've booked a table for two at seven."),
            ),
            make_guided(
                "en09-g2",
                "听写训练 2：播放音频并完整听写（注意 'd 缩略、弱读 of 与 didn't）：",
                "注意前半句是 She'd prefer（第三人称后却用动词原形 prefer），中间有 a cup of tea。",
                "后半句由 because 引出原因，含否定缩略 didn't。",
                "She'd prefer a cup of tea, because she didn't sleep well.",
                skill_ids=["english.s0.stress_weak_form", "english.s0.contractions_listen"],
                kind="dictation",
                material="音频提示：留心 prefer 前的轻 /d/，以及 didn't 后面紧跟动词原形 sleep。",
                media=make_media("tts", text="She'd prefer a cup of tea, because she didn't sleep well.", lang="en-US", hide_text=True),
                auto_check=make_auto_check("word_diff", target="She'd prefer a cup of tea, because she didn't sleep well."),
            ),
            make_guided(
                "en09-g3",
                "在句中快速连读时，词尾 -ed 常被后面的辅音盖住。结合语法线索选出正确一项（输入 A、B 或 C）：\n'Last Friday, he ___ the heavy boxes to the hall before noon.'",
                "句首有明确的过去时间锚点 Last Friday。",
                "A 为原形，C 为一般现在单三，都不符合 Last Friday。",
                "B。moved 的 /d/ 在 the 前虽轻，但时间状语 Last Friday 锁定过去式。",
                skill_ids=["english.s0.inflection_endings"],
                kind="choice",
                options=[
                    "move",
                    "moved",
                    "moves",
                ],
                answer="B",
                auto_check=make_auto_check("choice", answer="B"),
            ),
            make_guided(
                "en09-g4",
                "在自然语速读出 'We can wait for a list of names' 时，哪一组词通常保持**弱读**、不重读？（输入 A、B 或 C）",
                "功能词（介词、冠词、肯定句中的情态词 can）在无对比强调时往往弱读。",
                "wait、list、names 是核心实词，需要重读。",
                "C。can、for、a、of 在自然节奏中弱化，衬托实词节拍。",
                skill_ids=["english.s0.stress_weak_form"],
                kind="choice",
                options=[
                    "wait / list / names",
                    "We / wait / list",
                    "can / for / a / of",
                ],
                answer="C",
                auto_check=make_auto_check("choice", answer="C"),
            ),
        ],
        independent_tasks=[
            make_task(
                "en09-i1",
                "english.s0.09.family-a",
                "听写任务 A：点击播放音频（默认隐藏原文）。专注听辨 've 缩略、-ed 词尾、弱读 of / for、复数 -s 与 won't；请仅在作答框输入你听到的英文原句。",
                "播放 1.0x 与 0.8x 音频，逐词听写完整英文句子，完成后可用「听写逐词核对」检查。",
                [
                    "准确写出 I've 与 checked 的 -ed 词尾",
                    "弱读虚词 the / of / for 无遗漏",
                    "won't 与复数 books / copies 拼写准确",
                ],
                "I've checked the list of books for tomorrow, and we won't need extra copies.",
                skill_ids=["english.s0.stress_weak_form", "english.s0.contractions_listen", "english.s0.inflection_endings"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="I've checked the list of books for tomorrow, and we won't need extra copies.",
                    lang="en-US",
                    hide_text=True,
                ),
                rubric_levels=_RUBRIC_DICTATION,
                auto_check=make_auto_check(
                    "word_diff",
                    target="I've checked the list of books for tomorrow, and we won't need extra copies.",
                ),
            ),
            make_task(
                "en09-i2",
                "english.s0.09.family-b",
                "听写任务 B：点击播放音频（默认隐藏原文）。重点辨别 didn't、复数 notes、'd 缩略与弱读 for；请仅输入听到的英文原句。",
                "完整听写句子并自查缩略词与所有格，用「听写逐词核对」核对准确率。",
                [
                    "准确写出 didn't notice（不误加 -ed）与复数 notes",
                    "准确还原 he'd rather wait 中的 'd 缩略",
                    "正确听出弱读 for 与所有格 Sam's",
                ],
                "He didn't notice the notes on the desk, so he'd rather wait for Sam's call.",
                skill_ids=["english.s0.stress_weak_form", "english.s0.contractions_listen", "english.s0.inflection_endings"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="He didn't notice the notes on the desk, so he'd rather wait for Sam's call.",
                    lang="en-US",
                    hide_text=True,
                ),
                rubric_levels=_RUBRIC_DICTATION,
                auto_check=make_auto_check(
                    "word_diff",
                    target="He didn't notice the notes on the desk, so he'd rather wait for Sam's call.",
                ),
            ),
        ],
        delayed_retests=[
            make_task(
                "en09-r1",
                "english.s0.09.retest-a",
                "延后听写复测 A（全新句子）：含 've、-ed、弱读 of / for、didn't 与复数词尾；请仅在作答框输入听到的完整英文句子。",
                "隔日不看参考，听音频完成逐词听写并用「听写逐词核对」检验。",
                [
                    "还原 They've painted 与 two of the rooms",
                    "didn't finish（原形）与复数 stairs 无失误",
                    "补全弱读介词 for 及 Friday 大写",
                ],
                "They've painted two of the rooms, but they didn't finish the stairs for Friday.",
                skill_ids=["english.s0.stress_weak_form", "english.s0.contractions_listen", "english.s0.inflection_endings"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="They've painted two of the rooms, but they didn't finish the stairs for Friday.",
                    lang="en-US",
                    hide_text=True,
                ),
                rubric_levels=_RUBRIC_DICTATION,
                auto_check=make_auto_check(
                    "word_diff",
                    target="They've painted two of the rooms, but they didn't finish the stairs for Friday.",
                ),
            ),
            make_task(
                "en09-r2",
                "english.s0.09.retest-b",
                "延后听写复测 B（全新句子）：含 I'd、弱读 to / for 与 won't；请仅输入听到的完整英文句子。",
                "隔日独立听写全句，完成后用「听写逐词核对」检验是否漏掉弱读虚词。",
                [
                    "还原 I'd love to join 中的 'd 与弱读 to",
                    "准确区分 won't 与 want",
                    "in time for lunch 介词搭配完整",
                ],
                "I'd love to join the walk, yet the train won't arrive in time for lunch.",
                skill_ids=["english.s0.stress_weak_form", "english.s0.contractions_listen"],
                kind="dictation",
                media=make_media(
                    "tts",
                    text="I'd love to join the walk, yet the train won't arrive in time for lunch.",
                    lang="en-US",
                    hide_text=True,
                ),
                rubric_levels=_RUBRIC_DICTATION,
                auto_check=make_auto_check(
                    "word_diff",
                    target="I'd love to join the walk, yet the train won't arrive in time for lunch.",
                ),
            ),
        ],
        daily_collection=[
            "收集 3 个你在听写里最容易漏听的弱读短语（如 a cup of / list of / ready for），写下它们在常速里的听感。",
            "记下一处你靠「语法复查」而非「只靠耳朵」救回来的 -ed 或 -s 词尾。",
        ],
        practice=[
            "跟读示范语音 1.0x 版本，只用力拍手打在实词重音上（如 packed / box / notebooks / five），让虚词自然轻读带过。",
            "自测 won't vs want：连续快读 'I want to wait, but I won't wait' 三遍，听清元音与后面是否带 to 的区别。",
        ],
        sources=[
            make_citation("Adrian Underhill", "Sound Foundations", "Macmillan", "英语句重音、节奏群与功能词弱读体系"),
            make_citation("Michael Swan", "Practical English Usage", "4th ed., §546–556", "英文强弱读形式、缩略与词尾 -ed/-s 发音规则"),
        ],
    ),

    "0.10": make_lesson(
        "0.10",
        "因果、转折、顺序与小段落连贯",
        "消除 because...so 与 although...but 冗余，熟练运用因果、转折、时间顺序衔接词与清晰代词指代（it/they/this），写出逻辑紧凑的小段落。",
        [
            "english.s0.causal_contrast",
            "english.s0.sequence_cohesion",
            "english.s0.pronoun_reference",
        ],
        {
            "english.s0.causal_contrast": make_competency_entry("english", "coherence"),
            "english.s0.sequence_cohesion": make_competency_entry("english", "coherence"),
            "english.s0.pronoun_reference": make_competency_entry("english", "accuracy"),
        },
        benchmark_ref="CEFR B1 · Cambridge B1 Preliminary Writing · Swan PEU §71, §175 · Orwell *Politics and the English Language*",
        estimated_minutes=38,
        recommended_sessions=2,
        entry_check={
            "prompt": "用 1 分钟自问：为什么英文绝不能写 'Because it rained, so we stayed in'？句内连词（but / although）和连接副词（however / as a result）在标点上有什么不同？",
            "pass_hint": "能说出「单轨只留一个连词；however/as a result 不能直接用逗号硬粘两套主谓」，即可挑战示范文本。",
        },
        concept_brief=[
            {
                "title": "单轨逻辑与标点分工：彻底告别 because...so / although...but",
                "body": (
                    "中文常说「因为……所以……」「虽然……但是……」，但英语把从句连词（because, since, although）视为已经标明了逻辑轨道，因此主句前绝不能再放 so 或 but。\n"
                    "同时分清两类词的标点：\n"
                    "• 句内连词（because, since, so, although, but, while）：可把两个分句留在同一句话里。\n"
                    "• 句间衔接副词（however, as a result, meanwhile）：用来开启新句（或接在分号后），后面跟逗号，不能只用逗号把两句粘在一起。"
                ),
                "media": make_media(
                    "table",
                    headers=["逻辑关系", "句内连词（留在一句）", "句间衔接副词（另起句或分号后）", "典型避坑"],
                    rows=[
                        ["因果", "because / since / so", "As a result, ...", "禁止 Because..., so... 与 Since..., so..."],
                        ["转折·让步", "but / although / while", "However, ...", "禁止 Although..., but... 与 Though..., but..."],
                        ["顺序·并行", "then / while", "First, ... / Meanwhile, ... / In the end, ...", "多步过程不要全用 and then 串联。"],
                    ],
                ),
            },
            {
                "title": "清晰代词指代：让 it / they / this 不变成谜语",
                "body": (
                    "小段落写散，一半是因为连接词乱用，另一半是代词指代悬空：\n"
                    "• it 回指单数事物；they 回指复数名词（前面写的是单数名词，后面不能突然跳成 they）。\n"
                    "• this 可回指上一句整件事，但当上文同时出现两个动作或观点时，最好用 'this habit / this change / this delay' 把名词补回来，读者立刻明白你说的是哪一件事。"
                ),
                "media": make_media(
                    "table",
                    headers=["代词", "明确指向要求", "模糊弱例", "清晰强例"],
                    rows=[
                        ["it", "唯一单数名词先行词", "We fixed the printer and the cable, and it works.", "We fixed the printer, so it works smoothly now."],
                        ["they", "明确复数名词先行词", "The studio hired a new designer, and they arrived early.", "The volunteers arrived early, and they set up the chairs."],
                        ["this (+ 名词)", "上文整件事或特定现象", "He arrived late and lost the key. This annoyed her.", "He lost the key. This mistake delayed the whole team."],
                    ],
                ),
            },
        ],
        exemplar_contrast={
            "title": "中式双重连词+指代散乱 vs 清晰紧凑段落对照",
            "weak": (
                "Because our old lamp broke, so we went to the market. Although the shop was small, but they had many bulbs. "
                "We bought two warm bulbs, then we walked home. This was bright."
            ),
            "strong": (
                "Our old desk lamp broke yesterday, so we walked to the hardware market. Although the shop was small, "
                "it stocked plenty of bulbs. First, we tested two warm ones at the counter; in the end, we bought the pair "
                "and carried them home. As a result, the study corner looks bright again."
            ),
            "shifts": [
                "去掉 Because...so 与 Although...but 的双重连接，各只保留一个逻辑枢纽。",
                "把指代单数店铺的 they 改为 it；把指代两个灯泡（pair/ones）的模糊 This 改为明确的 them 与独立结果句 As a result...。",
                "用 First... in the end... As a result 拉出清晰推进节奏，避免机械堆砌 then。",
            ],
        },
        demo={
            "material": _DEMO_10_TEXT,
            "source_citation": make_citation(
                "George Orwell",
                "Politics and the English Language (1946)",
                "Public Domain / 教学改编节选",
                "依 CEFR A2→B1 目标简练适配，展示因果、转折、顺序与清晰代词指代",
            ),
            "media": make_media("tts", text=_DEMO_10_TEXT, lang="en-US", hide_text=False),
            "steps": (
                "①追踪因果线：首句用 because 交代「英语散文为何变模糊」；末句用 As a result 收束全段结论（浅白用词成为抵御糊涂思考的防线）。\n"
                "②追踪转折与让步：第二句用分号 + however 转出「句子看似热闹，实则掩盖真实画面」；第二段首句用 Although 让步（「虽然开头更费力，却替读者省去了猜测」），没有多加 but。\n"
                "③追踪顺序推进：First → Then → In the end 一步步拆解坏习惯如何形成；第二段 Meanwhile 并行补充另一条实用原则。\n"
                "④核对代词锁链：第一段 they 指代 careless writers（此处对应前文语境复数概念或单数 writer? 注意：前文用 a careless writer，若严格单数需用 they 作中性回指，本段中第二句 it 精准指代 the tired expression，this habit 精准回指前面「抓抽象词+垫废连接词」的做法，第二段 it 清晰回指 simple language，毫无悬空）。"
            ),
            "pitfall": "把 however 当成 but 直接用逗号连接两句（如 'The sentence sounds busy, however, it hides...'），或把 this 单独扔在句首却让读者猜不透它指哪句话。",
        },
        guided_practice=[
            make_guided(
                "en10-g1",
                "修正下面这句里的双重连接词错误，写出完整正确的英文句子：\n'Although the draft was short, but it explained the main reason clearly.'",
                "although 与 but 不能共存在同一句话里。",
                "删去 but，保留逗号后面的 it explained...",
                "Although the draft was short, it explained the main reason clearly.",
                skill_ids=["english.s0.causal_contrast"],
                kind="short_write",
                auto_check=make_auto_check(
                    "word_diff",
                    target="Although the draft was short, it explained the main reason clearly.",
                ),
            ),
            make_guided(
                "en10-g2",
                "选出逻辑清晰且标点、连接词完全正确的一项（输入 A、B 或 C）：",
                "检查是否存在 because...so 连用，以及 however 是否错用逗号硬粘两句。",
                "since 与 because 一样，也不能在主句前配 so。",
                "B。since 引导原因从句，主句直接接结果，无冗余 so。",
                skill_ids=["english.s0.causal_contrast"],
                kind="choice",
                options=[
                    "Because the printer broke down, so we sent the notes online.",
                    "Since the printer broke down, we sent the notes online.",
                    "The printer broke down, however, we sent the notes online.",
                ],
                answer="B",
                auto_check=make_auto_check("choice", answer="B"),
            ),
            make_guided(
                "en10-g3",
                "读下面这段话，选出代词与顺序词搭配最清晰的一项补全空缺（输入 A、B 或 C）：\n'First, we moved the desks away from the wet window. ___, the team wiped the floor dry. When the books arrived, ___ stayed on the high shelf until evening.'",
                "第一空需要表示「同一时间另一边也在发生」的衔接副词；第二空回指复数的 the books。",
                "meanwhile 表「与此同时」；复数名词用 they 回指。",
                "C。Meanwhile 衔接并行动作，they 准确回指复数 books。",
                skill_ids=["english.s0.sequence_cohesion", "english.s0.pronoun_reference"],
                kind="choice",
                options=[
                    "As a result / it",
                    "Although / this",
                    "Meanwhile / they",
                ],
                answer="C",
                auto_check=make_auto_check("choice", answer="C"),
            ),
            make_guided(
                "en10-g4",
                "把下面这组零散笔记整合成 3–4 句连贯英文（不少于 30 词），必须用上 first 与 however：\n'1) Check the bike tire pressure. 2) Oil the chain. 3) The brake still squeaked. 4) Walk to the station instead.'",
                "用 First... Then... 串起前两步；用 However, ... 引出刹车仍响的转折。",
                "最后用 so 或 As a result 交代步行去车站的结果。",
                "参考思路：First, I checked the bike tire pressure and oiled the chain. However, the front brake still squeaked, so I walked to the station instead.",
                skill_ids=["english.s0.causal_contrast", "english.s0.sequence_cohesion"],
                kind="short_write",
                auto_check=make_auto_check("writing_check", min_words=30, keywords=["first", "however"]),
            ),
        ],
        independent_tasks=[
            make_task(
                "en10-i1",
                "english.s0.10.family-a",
                (
                    "Flawed Draft to Fix:\n"
                    "'Because the campus café closed early for cleaning, so our reading group had to look for another spot. "
                    "First we tried the second-floor study room, then it was full. Although the yard bench was windy, but "
                    "we sat down there. This worked well because we brought thermos flasks.'"
                ),
                "把上面有语病和指代瑕疵的草稿改写成一段 55–90 词的清晰小段：清除双重连接词，理顺顺序、因果与转折（须包含 because、however、in the end），并把模糊的 This 改为具体指代。",
                [
                    "完全清除 Because...so 与 Although...but",
                    "正确使用标点区分 but/while 与 However",
                    "把模糊的 This 换成清晰指代（如 this outdoor plan / this choice）且无新语病",
                ],
                (
                    "参考改写：Our reading group had to look for another spot because the campus café closed early for "
                    "cleaning. First, we checked the second-floor study room; however, it was already full. Although the "
                    "yard bench felt windy, we sat there and opened our thermos flasks. In the end, this outdoor plan "
                    "worked smoothly, and we finished two chapters before dusk."
                ),
                skill_ids=["english.s0.causal_contrast", "english.s0.sequence_cohesion", "english.s0.pronoun_reference"],
                kind="short_write",
                rubric_levels=_RUBRIC_COHESION,
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["because", "however", "in the end"]),
            ),
            make_task(
                "en10-i2",
                "english.s0.10.family-b",
                (
                    "Situation: Describe a small change you made to your study routine or daily commute (e.g., moving a desk, "
                    "taking an earlier bus, or splitting a long task into steps)."
                ),
                "写一段 55–90 词的连贯说明短段：须准确运用 first、although、as a result 与至少一个清晰回指代词（it / they / this + 名词），并在段末用一句简短标注说明该代词回指哪一个词/事件。",
                [
                    "因果、让步与顺序词（first, although, as a result）语法和标点正确",
                    "无 because...so 或 although...but 冗余",
                    "代词回指对象明确无歧义",
                ],
                (
                    "参考要点：First, I moved my study lamp to the left side of the desk and put my phone in a drawer. "
                    "Meanwhile, I set a twenty-minute timer for each chapter. Although the first two evenings felt slow, "
                    "this simple habit cut out half of my distractions. As a result, it helped me finish my notes before ten.\n"
                    "代词标注：this simple habit 指代「移台灯、收手机、设二十分钟计时」这一调整；it 同样回指 this simple habit。"
                ),
                skill_ids=["english.s0.causal_contrast", "english.s0.sequence_cohesion", "english.s0.pronoun_reference"],
                kind="short_write",
                rubric_levels=_RUBRIC_COHESION,
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["first", "although", "as a result"]),
            ),
        ],
        delayed_retests=[
            make_task(
                "en10-r1",
                "english.s0.10.retest-a",
                (
                    "New Context — Community Garden Water-Saving Plan:\n"
                    "• Cause: Summer bills rose sharply.\n"
                    "• Step 1: Collect rainwater in two blue barrels.\n"
                    "• Contrast: Old hoses leaked / new drip lines save half the water.\n"
                    "• Step 2 & Result: Train volunteers → soil stays moist longer."
                ),
                "隔日不看参考，用 55–90 词写一段连贯汇报，自然用上 since、while、first、then 与清楚的 it/they 指代。",
                [
                    "正确用 since 引出原因且主句不加 so",
                    "用 while 对比旧水管与新滴灌线",
                    "first / then 顺序清晰，it/they 指代单复数准确",
                ],
                (
                    "参考要点：Since our summer water bills rose sharply, the garden team tested a simpler plan. First, "
                    "we placed two blue barrels under the roof to collect rainwater. While the old hoses leaked along the "
                    "path, the new drip lines deliver water straight to the roots, and they save nearly half the flow. "
                    "Then, we trained six volunteers to check the valves, so the soil stays moist much longer."
                ),
                skill_ids=["english.s0.causal_contrast", "english.s0.sequence_cohesion", "english.s0.pronoun_reference"],
                kind="short_write",
                rubric_levels=_RUBRIC_COHESION,
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["since", "while", "then"]),
            ),
            make_task(
                "en10-r2",
                "english.s0.10.retest-b",
                (
                    "New Context — Flawed Library Notice:\n"
                    "'Because the library stayed open until 10 p.m. last month, so more students used the quiet floor. "
                    "Although the heating cost went up, but the staff kept the trial going. They saved the schedule and "
                    "posted it online. As a result, it became very popular.'"
                ),
                "隔日改写这段有语病和指代问题的告示（55–90 词）：清除双重连接词，理清 They 与两个 it 各自指代谁，须保留 although 与 as a result。",
                [
                    "清除 Because...so 与 Although...but",
                    "They（the staff）与 it（避免连用两个模糊 it，明确区分「时刻表」与「延长开放试行」）清晰无歧义",
                    "although 与 as a result 标点及位置正确",
                ],
                (
                    "参考改写：Because the library stayed open until 10 p.m. last month, more students used the quiet floor. "
                    "Although heating costs went up, the staff kept the evening trial going. They saved the updated "
                    "schedule and posted the timetable online. As a result, this late-evening service became very popular "
                    "across the campus."
                ),
                skill_ids=["english.s0.causal_contrast", "english.s0.pronoun_reference"],
                kind="short_write",
                rubric_levels=_RUBRIC_COHESION,
                auto_check=make_auto_check("writing_check", min_words=55, keywords=["although", "as a result"]),
            ),
        ],
        daily_collection=[
            "从奥威尔或其他英文评论散文里摘出 1 段（4–5 句），圈出全部连接词与代词，并用箭头连回代词的先行词。",
            "把自己写过的英文短段做「双重连接词扫雷」：搜一遍 because / since / although，看同一句里是否多写了一个 so / but。",
        ],
        practice=[
            "拿一段写得零散的 4 句话，尝试用两套不同的连接方式改写（一套用句内连词 so/but，一套用句首副词 However/As a result），对比节奏差别。",
            "通读改写后的段落，把每个独立出现的 this 后面补上一个精准名词（如 this delay / this rule），检验意思是否瞬间更清楚。",
        ],
        sources=[
            make_citation("George Orwell", "Politics and the English Language", "1946, Public Domain", "清晰说理文风典范：以具体动词、简明逻辑与准确指代取代空洞套话"),
            make_citation("Michael Swan", "Practical English Usage", "4th ed., §71, §175", "although/but、because/so 单轨原则与话语衔接副词标点规则"),
        ],
    ),
}


ENGLISH_EXAM: dict = {
    "unit_id": "0.exam",
    "title": "Stage 0 综合检验：迷你 KET→PET 四板块闭环",
    "objective": "综合检验过去与将来时态、情态边界、得体交际语用、自然听写与段落连贯表达，完成从 CEFR A2 到 B1 门槛的闭环验收。",
    "benchmark_ref": "CEFR A2 → B1 · Cambridge A2 Key / B1 Preliminary 四板块综合对标",
    "skill_ids": [
        "english.s0.past_timeline",
        "english.s0.future_forms",
        "english.s0.pragmatic_request",
        "english.s0.stress_weak_form",
        "english.s0.causal_contrast",
    ],
    "competency_map": {
        "english.s0.past_timeline": make_competency_entry("english", "comprehension"),
        "english.s0.future_forms": make_competency_entry("english", "accuracy"),
        "english.s0.pragmatic_request": make_competency_entry("english", "transfer"),
        "english.s0.stress_weak_form": make_competency_entry("english", "comprehension"),
        "english.s0.causal_contrast": make_competency_entry("english", "coherence"),
    },
    "prerequisites": [],
    "estimated_minutes": 45,
    "recommended_sessions": 1,
    "independent_tasks": [
        make_task(
            "en0-exam-a",
            "english.s0.exam.family-a",
            _EXAM_READING_TEXT,
            (
                "板块一 · 阅读理解与摘要（共约 65–95 词）：\n"
                "1) Explain two facts about the café's timeline (when it started, and how it has changed since 2022).\n"
                "2) What is the difference between paying (don't have to) and staying at the table (must)?\n"
                "3) Write a 2-sentence summary in your own words using since and however (avoid copying whole sentences)."
            ),
            [
                "时间轴事实准确（four years ago started; over 30 volunteers joined since 2022; going to add sewing station next month）",
                "准确分辨「不必付费」与「必须留在桌旁」的规则边界",
                "两句摘要用自己的话写清因果与转折，无 because...so / although...but",
            ],
            (
                "参考要点：\n"
                "1) The Repair Café started four years ago with minimal tools, and more than thirty volunteers have "
                "joined since 2022.\n"
                "2) Visitors do not have to pay for repairs, but they must stay at the table to learn how the fix works.\n"
                "3) Summary: Since the café opened four years ago, it has grown into a busy neighborhood skill-sharing "
                "project. However, guests still must remain with volunteers during repairs, and the team is going to "
                "expand into a sewing station next month."
            ),
            skill_ids=["english.s0.past_timeline", "english.s0.future_forms", "english.s0.causal_contrast"],
            kind="reading_summary",
            rubric_levels=make_rubric(
                "漏掉原文关键时间/规则对照，或摘要照抄原句、出现双重连词或情态误读。",
                "三个问题均切中原文事实与规则边界，摘要用自己的话连接基本通顺。",
                "信息压缩凝练、不照抄原句，时态与情态细节零失误，因果转折自然。",
            ),
            auto_check=make_auto_check("writing_check", min_words=55, keywords=["since", "however"]),
        ),
        make_task(
            "en0-exam-b",
            "english.s0.exam.family-b",
            (
                "板块二 · 真实场景邮件写作（90–120 词）：\n"
                "Situation: You are helping coordinate a weekend neighborhood book swap. Write an email to coordinator Elena:\n"
                "• Report one thing you already finished and one step you completed yesterday (Present Perfect + Simple Past).\n"
                "• Politely decline Friday's 9:00 a.m. setup slot and propose a concrete alternative time (register + rescheduling).\n"
                "• State what your small team is going to prepare next, and clarify one rule (e.g., volunteers don't have to bring boxes)."
            ),
            "写一封 90–120 词的真实英文邮件（包含称呼与落款），自然串联过去完成进度、昨日动作、礼貌改期、将来打算、情态规则与清晰的因果/转折连接。",
            [
                "词数落在 90–120 词区间，邮件语域得体自然",
                "准确区分一般过去（yesterday）与现在完成（already）",
                "委婉拒绝周五上午并给出具体可确认的替代时段",
                "无 because...so、although...but 或高频中式搭配失误",
            ],
            (
                "参考要点（约 105 词）：\n"
                "Hi Elena,\n"
                "I've already sorted the donated children's books for this weekend's swap, and I printed the room signs "
                "yesterday afternoon. However, I'm afraid I can't join Friday's 9:00 a.m. setup because I have an early "
                "dentist appointment. Could I come in on Friday at 1:30 p.m. instead? Please let me know if that works.\n"
                "Meanwhile, my small team is going to set up the check-in desk and test the labels. Also, volunteers don't "
                "have to bring cardboard boxes, since we kept twenty clean ones in the storage closet.\n"
                "Best,\n"
                "Lin"
            ),
            skill_ids=["english.s0.past_timeline", "english.s0.future_forms", "english.s0.pragmatic_request", "english.s0.causal_contrast"],
            kind="email_write",
            rubric_levels=make_rubric(
                "不足 75 词，或遗漏要求要点；出现严重时态冲突、生硬拒绝或双重连接词。",
                "要点齐全、字数达标，语域得体，时态与情态基本准确，段落逻辑清楚。",
                "90–120 词节奏紧凑地道，时间轴、情态梯度、委婉改期与衔接词全部一次到位，零 Chinglish。",
            ),
            auto_check=make_auto_check("writing_check", min_words=90, keywords=["already"], optional_keywords=["could", "however"]),
        ),
    ],
    "delayed_retests": [
        make_task(
            "en0-exam-r1",
            "english.s0.exam.retest-a",
            (
                "板块三 · 听写与纠偏复测：\n"
                "一位同学写出了下面这句有语法/用词错误的草稿：\n"
                "'Although the hall was crowded, but we already move the chairs to tonight.'\n"
                "下方音频是修改后的正确地道英文。请点击播放音频，只在作答框内输入你听到的正确英文原句（完成后点击「听写逐词核对」，再自查为何删去 but、补回 've 与改用 for）。"
            ),
            "隔日播放音频并逐词听写出修正后的完整英文句子（勿把中文解释写进输入框，以免影响听写逐词比对）。",
            [
                "准确听出并写出 We've 与 already moved 的完成时形态",
                "准确写出 won't need extra chairs（区分 won't 与 want，复数 chairs 不漏）",
                "能对照草稿指出原句删去了多余的 but 并改对了介词 for",
            ],
            (
                "We've already checked the rooms for Monday, so we won't need extra chairs.\n"
                "自查对照：相比容易堆出 although...but 与漏掉 've / 介词的草稿，正确句采用单轨 so 连接因果，保留 We've already checked 完成时，并用 for Monday 与 won't need 准确收束。"
            ),
            skill_ids=["english.s0.stress_weak_form", "english.s0.past_timeline", "english.s0.causal_contrast"],
            kind="dictation",
            media=make_media(
                "tts",
                text="We've already checked the rooms for Monday, so we won't need extra chairs.",
                lang="en-US",
                hide_text=True,
            ),
            rubric_levels=_RUBRIC_DICTATION,
            auto_check=make_auto_check(
                "word_diff",
                target="We've already checked the rooms for Monday, so we won't need extra chairs.",
            ),
        ),
        make_task(
            "en0-exam-r2",
            "english.s0.exam.retest-b",
            (
                "板块四 · 替代情境实战写作（85–120 词）：\n"
                "New Scenario: Your study-group lead invited you to host an online review session on Wednesday at 7:00 p.m. "
                "Write a reply message:\n"
                "• Mention how long you have been in the group (since) and one note set you compiled last night.\n"
                "• Politely refuse Wednesday 7:00 p.m. and offer Thursday 8:00 p.m. instead.\n"
                "• Remind members what they don't have to prepare beforehand, and connect reasons cleanly without double conjunctions."
            ),
            "隔日不看前题范文，在全新情境下独立写出 85–120 词的英文回复消息。",
            [
                "包含 since 时长/起点与昨晚一般过去动作",
                "礼貌拒绝周三并提出周四替代方案（含 instead）",
                "准确使用 don't have to 且全段无 Chinglish 或双重连词",
            ],
            (
                "参考要点（约 100 词）：\n"
                "Hi Sam,\n"
                "I've been part of this study group since September, and I really enjoy our weekly talks. Last night, "
                "I typed up the summary cards for Chapter 4. However, I'm afraid I can't host the session this Wednesday "
                "at 7:00 p.m. because I have an evening shift at the lab. Could we run it on Thursday at 8:00 p.m. instead?\n"
                "Also, members don't have to print the worksheet beforehand, since I'll share the clean slides on screen. "
                "Let me know by tomorrow noon if Thursday works for everyone!\n"
                "Best,\n"
                "Maya"
            ),
            skill_ids=["english.s0.past_timeline", "english.s0.pragmatic_request", "english.s0.future_forms", "english.s0.causal_contrast"],
            kind="email_write",
            rubric_levels=make_rubric(
                "词数不足或漏掉核心时间、替代方案、免除义务要点。",
                "完整覆盖全部交际与语法要求，句意清楚、基本无硬伤。",
                "语域自然流畅、时态与情态严密、因果转折零冗余，达到 B1 门槛独立产出水准。",
            ),
            auto_check=make_auto_check("writing_check", min_words=85, keywords=["since", "don't have to", "instead"]),
        ),
    ],
    "sources": [
        make_citation("Cambridge Assessment English", "A2 Key & B1 Preliminary Specifications", "2020+", "Stage 0 综合验收阅读、邮件写作、听写与交际四板块对标基准"),
        make_citation("Raymond Murphy / Michael Swan", "English Grammar in Use & Practical English Usage", "5th / 4th ed.", "时态时间轴、情态梯度与句法衔接核验标准"),
        make_citation("Michael McCarthy & Felicity O'Dell", "English Collocations in Use (Intermediate)", "2nd ed.", "动宾、介词与日常交际高频自然搭配标准"),
    ],
}
