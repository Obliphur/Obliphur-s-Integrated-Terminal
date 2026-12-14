# -*- coding: utf-8 -*-
"""文学素养 Stage 0–4 课程大纲：自由选材 + 跨体裁通用能力轴 + 分阶段考核。"""

from __future__ import annotations

import copy

LIT_GENRES: list[dict] = [
    {
        "id": "documentary",
        "label": "纪实文学",
        "short": "纪实",
        "focus_hint": "侧重白描细节、叙述距离、多方信源的张力与克制留白。",
    },
    {
        "id": "nonfiction",
        "label": "非虚构 / 社科",
        "short": "非虚构",
        "focus_hint": "侧重核心命题拆解、证据链强度、隐含前提与反驳策略。",
    },
    {
        "id": "fantasy",
        "label": "奇幻 / 科幻",
        "short": "奇幻",
        "focus_hint": "侧重世界观规则自洽、POV 视点切换、伏笔与信息延迟释放。",
    },
    {
        "id": "fiction",
        "label": "虚构小说",
        "short": "小说",
        "focus_hint": "侧重人物动机弧光、叙事视角、场景冲突与情感留白。",
    },
    {
        "id": "classic",
        "label": "古典与纯文学",
        "short": "纯文学",
        "focus_hint": "侧重意象母题、句法节奏、潜台词与复调张力。",
    },
    {
        "id": "essay",
        "label": "随笔 / 散文",
        "short": "随笔",
        "focus_hint": "侧重个人视角、思维跳跃的线索、物我映射与语言质地。",
    },
    {
        "id": "free",
        "label": "自由不限",
        "short": "自由",
        "focus_hint": "不预设体裁，直接围绕手头节选训练文本抓准与原文立据。",
    },
]

GENRE_MAP = {g["id"]: g for g in LIT_GENRES}

LIT_STAGES: list[dict] = [
    {
        "stage": 0,
        "title": "Stage 0 · 自由入门与阅读肌肉",
        "subtitle": "100% 题材自选 · 抓准原文、立据回答",
        "freedom_policy": "100% 题材自选：从你最想读的纪实、非虚构或奇幻/小说任意起步。",
        "goal": "建立「贴原文—摘关键句—抓脉络—写短评」的日常细读节奏，不把脑补当文本。",
        "exam_id": "0.exam",
    },
    {
        "stage": 1,
        "title": "Stage 1 · 细读与证据锚定",
        "subtitle": "100% 题材自选 · 区分事实与推断",
        "freedom_policy": "100% 题材自选：延续你喜欢的书目，强化段落功能与伏笔/前提辨识。",
        "goal": "能把每个判断落回具体原话与细节，识别文本里的隐藏信息与情感转折。",
        "exam_id": "1.exam",
    },
    {
        "stage": 2,
        "title": "Stage 2 · 技法观察镜头",
        "subtitle": "主线自选 + 观察镜头 · 看见作者怎么写",
        "freedom_policy": "主线自选 + 技法镜头：仍读自己的主线书目，每单元挂一个叙事/论证观察镜。",
        "goal": "跳出「讲了什么」，系统观察视角站位、结构节奏与意象修辞如何制造效果。",
        "exam_id": "2.exam",
    },
    {
        "stage": 3,
        "title": "Stage 3 · 深挖思辨与跨体裁对照",
        "subtitle": "主线深挖 + 跨体裁对照 · 反照真实感与盲区",
        "freedom_policy": "主线深挖 + 跨体裁对照：在主线之外引入对照读法，用另一类体裁反照本类技法。",
        "goal": "辨识不可靠叙述、论证盲区与反讽潜台词，完成批判性短评与首次跨体裁比较。",
        "exam_id": "3.exam",
    },
    {
        "stage": 4,
        "title": "Stage 4 · 独立审美与互文策展",
        "subtitle": "自主阅读品格 · 跨文本互文与书单构建",
        "freedom_policy": "完全自主策展：围绕母题、时代语境与跨体裁对照形成稳定独立的文学判断。",
        "goal": "独立完成深度跨体裁比较与长篇书评，并能根据自身阅读光谱策划延伸书单。",
        "exam_id": "4.exam",
    },
]


def _q(qid: str, prompt: str, hint: str, dim: str) -> dict:
    return {"id": qid, "prompt": prompt, "hint": hint, "dim": dim}


def _gq(
    default_qs: list[dict],
    documentary: list[dict] | None = None,
    nonfiction: list[dict] | None = None,
    fantasy: list[dict] | None = None,
    fiction: list[dict] | None = None,
    classic: list[dict] | None = None,
    essay: list[dict] | None = None,
) -> dict:
    out = {"default": default_qs}
    if documentary:
        out["documentary"] = documentary
    if nonfiction:
        out["nonfiction"] = nonfiction
    if fantasy:
        out["fantasy"] = fantasy
    if fiction:
        out["fiction"] = fiction
    if classic:
        out["classic"] = classic
    if essay:
        out["essay"] = essay
    return out


LIT_UNITS: list[dict] = [
    # ---- Stage 0 ----
    {
        "id": "0.1",
        "stage": 0,
        "title": "完整节选与核心脉络",
        "lens": "文本抓准",
        "objective": "用自己的话忠实概括这段节选写了什么，不漏主干、不自行脑补。",
        "skills": ["lit.comprehension", "lit.summary"],
        "min_review_chars": 80,
        "review_prompt": "用 80–150 字写下你对这一段的第一感受，并说明这段在整本书或当前章节里推进了什么。",
        "genre_questions": _gq(
            [
                _q("q1", "这一段的核心事件或核心意思是什么？请用 2–3 句话忠实概括。", "只写原文明确呈现的内容。", "comprehension"),
                _q("q2", "哪一处细节或原句最能代表这一段的重心？为什么？", "请结合你摘录的原句作答。", "evidence"),
            ],
            documentary=[
                _q("q1", "这段纪实描写里出现了哪些具体的人物、时间或地点事实？", "分清作者亲见/转述的事实脉络。", "comprehension"),
                _q("q2", "作者保留了哪个看似不起眼却最真实的生活细节？", "尽量指明原文里的动作、物件或原话。", "evidence"),
            ],
            nonfiction=[
                _q("q1", "这一段作者最想确立的核心判断或问题是什么？", "先找主题句，再用自己的话转述。", "comprehension"),
                _q("q2", "作者用什么例子、数据或现象来支撑这个判断？", "指出原文中的具体论据。", "evidence"),
            ],
            fantasy=[
                _q("q1", "这一段推进了什么剧情，或交代了哪条世界观/设定规则？", "注意奇幻设定里的限制条件或代价。", "comprehension"),
                _q("q2", "哪个描写细节最能让你感受到这个异世界/情境的质感？", "结合摘录原句说明。", "evidence"),
            ],
        ),
    },
    {
        "id": "0.2",
        "stage": 0,
        "title": "关键句摘录与立据",
        "lens": "原文立据",
        "objective": "学会把每个阅读判断钉回原文的具体字句，拒绝空泛赞叹。",
        "skills": ["lit.evidence", "lit.quoting"],
        "min_review_chars": 80,
        "review_prompt": "挑出你最想记住的一句原话，写一段 80 字以上的小札记，说明它为什么打动你或启发了你。",
        "genre_questions": _gq(
            [
                _q("q1", "你给出的核心判断，在原文中具体对应哪几句话？请点明依据。", "避免只说「感觉很厉害」，写清句子落点。", "evidence"),
                _q("q2", "如果把你摘录的关键句删掉，这段文字会损失什么信息或氛围？", "对比删前与删后的差别。", "craft"),
            ],
            nonfiction=[
                _q("q1", "这一段里最关键的因果句或转折句是哪一句？它连接了哪两个概念？", "引用原句中的关联词。", "evidence"),
                _q("q2", "作者在下结论时，语气是斩钉截铁还是留有余地？从哪些词能看出来？", "留意「往往」「可能」「几乎」等限定词。", "craft"),
            ],
        ),
    },
    {
        "id": "0.3",
        "stage": 0,
        "title": "人物或论点关系梳理",
        "lens": "关系与张力",
        "objective": "理清人物之间的利益/情感张力，或论点之间的支持/对立关系。",
        "skills": ["lit.comprehension", "lit.structure"],
        "min_review_chars": 80,
        "review_prompt": "站在其中一方（或反方观点）的角度，写 80 字以上的换位思考。",
        "genre_questions": _gq(
            [
                _q("q1", "这段文本里最主要的两股力量（人物冲突、或正反观点）分别是什么？", "说清各自想要什么或主张什么。", "comprehension"),
                _q("q2", "原文通过什么动作、对话或反例把这种张力写出来的？", "用具体原句做支撑。", "evidence"),
            ],
            fantasy=[
                _q("q1", "这一段里角色的目标和眼前的阻碍（规则、敌人或内心犹豫）是什么？", "点出冲突的核心。", "comprehension"),
                _q("q2", "角色做出的选择，暴露了他/她怎样的性格底色？", "结合原文细节说明。", "reflection"),
            ],
        ),
    },
    {
        "id": "0.4",
        "stage": 0,
        "title": "首篇微短评输出",
        "lens": "综合起步",
        "objective": "把前面练过的概括、引证和个人判断合成为一篇完整的入门微短评。",
        "skills": ["lit.reflection", "lit.writing"],
        "min_review_chars": 100,
        "review_prompt": "写一篇 100 字以上的完整微短评：包含「这段讲了什么 + 一处原文引证 + 你自己的一个判断或疑问」。",
        "genre_questions": _gq(
            [
                _q("q1", "这一段里最值得被保留或追问的一个点是什么？", "选一个具体切口，不要贪多。", "comprehension"),
                _q("q2", "你的判断分别由原文的哪一处细节支撑？", "至少落回一处原文词句。", "evidence"),
            ],
        ),
    },
    # ---- Stage 1 ----
    {
        "id": "1.1",
        "stage": 1,
        "title": "事实与推断边界",
        "lens": "事实核验",
        "objective": "严格区分「原文明确写出的事实」与「读者顺着读出的合理推断」。",
        "skills": ["lit.comprehension", "lit.evidence"],
        "min_review_chars": 110,
        "review_prompt": "写一段 110 字以上的读后辨析：指出你在这段里最容易「过度脑补」的地方，以及原文实际边界在哪里。",
        "genre_questions": _gq(
            [
                _q("q1", "哪些信息是原文白纸黑字写明的？哪些是你结合语境推断出来的？", "请分成两小点写清。", "comprehension"),
                _q("q2", "支持你那条推断的原文线索是什么？有没有另一种解释的可能？", "给出原文证据并尝试反问。", "reflection"),
            ],
            documentary=[
                _q("q1", "在这段纪实记录中，哪些是受访者口述/客观记录，哪些带有作者的整理与倾向？", "留意引语与旁白的切换。", "comprehension"),
                _q("q2", "作者是否对未亲眼所见的部分做出了保留？原话怎么处理的？", "锚定具体表述。", "evidence"),
            ],
            nonfiction=[
                _q("q1", "作者在这里陈述了什么可核验事实，又由此跨出了哪一步推论？", "区分「是什么」和「这意味着什么」。", "comprehension"),
                _q("q2", "从事实到推论之间，有没有默认成立但没明说的前提？", "尝试找出一处隐含前提。", "reflection"),
            ],
        ),
    },
    {
        "id": "1.2",
        "stage": 1,
        "title": "细节伏笔与隐含信息",
        "lens": "微细节追踪",
        "objective": "捕捉表面平淡却承担着伏笔、性格暗示或反证作用的细节。",
        "skills": ["lit.evidence", "lit.craft"],
        "min_review_chars": 110,
        "review_prompt": "挑出这段里最「意在言外」的一处细节，写 110 字以上分析它背后藏着什么。",
        "genre_questions": _gq(
            [
                _q("q1", "原文哪一个看似顺手一笔的细节，其实暗示了后面的变化或人物心理？", "精确指出该细节所在位置。", "evidence"),
                _q("q2", "如果作者直接把这层意思说破，效果会有什么不同？", "体会克制与暗示的差别。", "craft"),
            ],
            fantasy=[
                _q("q1", "这一段里有没有埋下尚未完全解释的设定、器物或对话伏笔？", "摘出相关细节。", "evidence"),
                _q("q2", "作者通过什么方式让读者感到「这里以后会出事」？", "分析信息释放的节奏。", "craft"),
            ],
        ),
    },
    {
        "id": "1.3",
        "stage": 1,
        "title": "段落功能与情绪转折",
        "lens": "段落结构",
        "objective": "看清不同段落在整段节选里分别负责铺垫、加速、转折还是收束。",
        "skills": ["lit.craft", "lit.structure"],
        "min_review_chars": 110,
        "review_prompt": "描述这一段阅读时你的情绪或认知节奏曲线（例如从平静到紧绷，或从疑惑到豁然），不少于 110 字。",
        "genre_questions": _gq(
            [
                _q("q1", "这段节选的气氛或重心是在哪一句话附近发生转折的？", "找出转折点原句。", "evidence"),
                _q("q2", "转折前后，作者的句式长短或描写密度有什么变化？", "对比前后的写法。", "craft"),
            ],
        ),
    },
    {
        "id": "1.4",
        "stage": 1,
        "title": "带引证的 200 字评述",
        "lens": "Stage 1 综合",
        "objective": "写出既有准确复述、又有至少两处原文锚定引证的紧凑短评。",
        "skills": ["lit.evidence", "lit.reflection"],
        "min_review_chars": 140,
        "review_prompt": "写一段 140–240 字的紧凑短评，至少自然嵌入两处原文词句作为依据，并亮出你自己的明确观点。",
        "genre_questions": _gq(
            [
                _q("q1", "你本篇短评打算围绕哪个核心命题展开？", "一句话先立住靶心。", "comprehension"),
                _q("q2", "你准备嵌入哪两处原文词句来撑住这个观点？", "写清引句与论点的对应关系。", "evidence"),
            ],
        ),
    },
    # ---- Stage 2 ----
    {
        "id": "2.1",
        "stage": 2,
        "title": "叙事视角与作者站位",
        "lens": "视角镜头",
        "objective": "识别这段是谁在看、站在多远看，以及这个视角刻意屏蔽了什么。",
        "skills": ["lit.craft", "lit.perspective"],
        "min_review_chars": 120,
        "review_prompt": "如果把这段改用另一个人物（或完全冷静的第三方/反对者）的视角来写，会多出什么、又丢掉什么？写 120 字以上分析。",
        "genre_questions": _gq(
            [
                _q("q1", "这段文字采用了什么视角或论述站位（第一人称贴近、第三人称限知、全知旁白，还是学者/记者立场）？", "从人称和心理描写权限判断。", "craft"),
                _q("q2", "这个视角让你看见了什么，又刻意让你看不见什么？", "结合原文盲区作答。", "reflection"),
            ],
            documentary=[
                _q("q1", "记者/作者在这段里离现场有多近？是隐身旁观，还是亲自入镜？", "找出现场感的文字线索。", "craft"),
                _q("q2", "这种叙述距离给受访者带来了尊重、压迫感还是别的什么效果？", "结合原句分析。", "reflection"),
            ],
            nonfiction=[
                _q("q1", "作者在这段里站的是哪一方或哪种学科视角？他如何对待潜在的反对声音？", "看作者是否先替反方说话。", "craft"),
                _q("q2", "如果换一个利益相关方来看这段材料，结论会怎样动摇？", "提出一个合理反问。", "reflection"),
            ],
        ),
    },
    {
        "id": "2.2",
        "stage": 2,
        "title": "结构节奏与推进策略",
        "lens": "节奏镜头",
        "objective": "分析作者如何控制信息密度、快慢切换与悬念延迟。",
        "skills": ["lit.craft", "lit.structure"],
        "min_review_chars": 120,
        "review_prompt": "拆解这一段的时间/逻辑推进方式（顺叙、插叙、并置、层层递进还是先果后因），写 120 字以上评价它为什么有效或略显拖沓。",
        "genre_questions": _gq(
            [
                _q("q1", "这段文字哪里写得极快（概括带过），哪里突然放慢（一帧一帧细写）？", "找出快慢反差最明显的两处。", "craft"),
                _q("q2", "作者为什么把篇幅花在放慢的那一处？它承担了什么功能？", "结合上下文推进作答。", "comprehension"),
            ],
        ),
    },
    {
        "id": "2.3",
        "stage": 2,
        "title": "意象母题与修辞张力",
        "lens": "意象与语言",
        "objective": "辨识反复出现的意象、隐喻或概念词，看语言质地如何放大主题。",
        "skills": ["lit.craft", "lit.style"],
        "min_review_chars": 120,
        "review_prompt": "抓住这段里最核心的一个意象、比喻或关键词，写 120 字以上分析它如何把抽象的道理/情绪具象化。",
        "genre_questions": _gq(
            [
                _q("q1", "这一段里有没有反复出现、或格外刺眼的物象、色彩、声音或核心术语？", "摘出具体词句。", "evidence"),
                _q("q2", "这个意象/修辞除了字面意思，还额外携带了什么情绪或暗示？", "分析字面之外的张力。", "craft"),
            ],
        ),
    },
    {
        "id": "2.4",
        "stage": 2,
        "title": "技法专题拆解短评",
        "lens": "Stage 2 综合",
        "objective": "不谈喜不喜欢，只用「视角—节奏—语言」三把尺子写一篇纯技法拆解。",
        "skills": ["lit.craft", "lit.reflection"],
        "min_review_chars": 150,
        "review_prompt": "写一篇 150 字以上的技法拆解短评：明确指出作者用了哪 1–2 个具体写法，以及这些写法是否真的服务好了他想表达的内容。",
        "genre_questions": _gq(
            [
                _q("q1", "你决定重点解剖这段的哪一个写作/论证技法？", "从视角、结构或语言里选一个。", "craft"),
                _q("q2", "这个技法在原文哪一句体现得最明显？如果换一种写法会怎样？", "有对比才有说服力。", "evidence"),
            ],
        ),
    },
    # ---- Stage 3 ----
    {
        "id": "3.1",
        "stage": 3,
        "title": "不可靠叙述与论证盲区",
        "lens": "批判性怀疑",
        "objective": "不再全盘接受叙述者或作者的引导，主动排查偏见、省略与逻辑滑坡。",
        "skills": ["lit.reflection", "lit.critical"],
        "min_review_chars": 150,
        "review_prompt": "写一篇 150 字以上的「逆向阅读笔记」：找出文本中一处可疑、偏颇或刻意回避的空白，并说明你的怀疑依据。",
        "genre_questions": _gq(
            [
                _q("q1", "叙述者/作者最想让你相信什么？他在哪一处最用力地说服你？", "找出说服力最集中的句子。", "comprehension"),
                _q("q2", "这段话里有没有自相矛盾、以偏概全、或叙述者自身局限导致的盲区？", "用原文内部的裂隙做证据。", "reflection"),
            ],
        ),
    },
    {
        "id": "3.2",
        "stage": 3,
        "title": "留白、反讽与潜台词",
        "lens": "弦外之音",
        "objective": "读懂正文「没写出来」的部分，辨识反讽、冷幽默与克制背后的重锤。",
        "skills": ["lit.craft", "lit.reflection"],
        "min_review_chars": 150,
        "review_prompt": "分析这一段最精彩的一处「没说出口的话」（留白或反讽），写 150 字以上说明读者是怎么补全它的。",
        "genre_questions": _gq(
            [
                _q("q1", "原文哪句话表面平静或客气，实际藏着反讽、悲凉或尖锐批评？", "引用原句并指出反差。", "evidence"),
                _q("q2", "这种反差是由语境、语气词还是前后事实错位制造出来的？", "拆解反讽机制。", "craft"),
            ],
        ),
    },
    {
        "id": "3.3",
        "stage": 3,
        "title": "跨体裁对照初探",
        "lens": "跨体裁对照",
        "objective": "把当前体裁的文本与另一种体裁放在一起对照（如奇幻对照纪实、非虚构对照小说），看各自如何制造「真实感」。",
        "skills": ["lit.contrast", "lit.reflection"],
        "min_review_chars": 160,
        "review_prompt": "结合你读过的另一类体裁（比如平时读奇幻就对照纪实，读非虚构就对照小说），写 160 字以上对比：两者在「让读者信服」这件事上分别靠什么？",
        "genre_questions": _gq(
            [
                _q("q1", "如果把今天这段材料放进另一种完全不同的体裁里重写，最先需要改变的是什么？", "例如从报告改为小说，或从奇幻改为编年史。", "craft"),
                _q("q2", "你所选的当前体裁，在表现同一主题时有哪些独特优势与天然短板？", "立足原文做跨界对比。", "reflection"),
            ],
        ),
    },
    {
        "id": "3.4",
        "stage": 3,
        "title": "批判性短评写作",
        "lens": "Stage 3 综合",
        "objective": "写出一篇既能共情理解作者意图、又能冷静指出局限的平衡短评。",
        "skills": ["lit.critical", "lit.writing"],
        "min_review_chars": 180,
        "review_prompt": "写一篇 180 字以上的批判性短评：先公允概括作者做到最好的一点，再有理有据地提出一处保留意见或延伸追问。",
        "genre_questions": _gq(
            [
                _q("q1", "这段文本最值得肯定的核心成就在哪里？（需有原文锚点）", "先立公允基准。", "evidence"),
                _q("q2", "你对它最核心的保留意见、质疑或未竟之问是什么？", "避免情绪化否定，写清逻辑。", "reflection"),
            ],
        ),
    },
    # ---- Stage 4 ----
    {
        "id": "4.1",
        "stage": 4,
        "title": "跨文本互文与母题演变",
        "lens": "互文网络",
        "objective": "把眼前文本放进更大的文学/思想谱系里，看见同类母题在不同作品里的回响与变奏。",
        "skills": ["lit.intertext", "lit.reflection"],
        "min_review_chars": 180,
        "review_prompt": "将这段文本与你读过的另一部作品（可跨体裁）建立互文联系，写 180 字以上比较它们对同一母题的不同回答。",
        "genre_questions": _gq(
            [
                _q("q1", "这段节选触及了哪个反复出现在文学史/思想史中的核心母题或命题？", "提炼母题名称与表现。", "comprehension"),
                _q("q2", "与你记忆中的另一部相关作品相比，本书在这个母题上做了什么新推进或反写？", "指明异同与各自得失。", "reflection"),
            ],
        ),
    },
    {
        "id": "4.2",
        "stage": 4,
        "title": "时代语境与作者局限",
        "lens": "语境透视",
        "objective": "理解文本背后的时代条件与作者位置，既不苛求古人，也不盲从光环。",
        "skills": ["lit.context", "lit.critical"],
        "min_review_chars": 180,
        "review_prompt": "分析作者所处的时代、阶层或知识视野如何塑造了这段文字（180 字以上），指出其历史洞见与不可避免的局限。",
        "genre_questions": _gq(
            [
                _q("q1", "这段文本里哪些用词、假设或情绪明显带着特定时代或作者身份的烙印？", "回到原文找印记。", "evidence"),
                _q("q2", "放到今天重读，哪些部分依然锋利有效，哪些部分已经需要被修正或补充？", "做跨时代的审视。", "reflection"),
            ],
        ),
    },
    {
        "id": "4.3",
        "stage": 4,
        "title": "深度跨体裁比较研究",
        "lens": "跨界深研",
        "objective": "对主线体裁与对照体裁做结构、修辞与伦理层面的深度比较。",
        "skills": ["lit.contrast", "lit.craft"],
        "min_review_chars": 200,
        "review_prompt": "写一篇 200 字以上的跨体裁比较微论文：比较本节选所属体裁与另一种体裁在「处理痛苦/冲突/复杂性」上的方法论差异。",
        "genre_questions": _gq(
            [
                _q("q1", "在这段材料里，作者选择了哪种体裁惯例来处理复杂或沉重的事物？", "看作者是直面、隐喻还是抽离。", "craft"),
                _q("q2", "如果交给你选的对照体裁来处理同一个题材，结果在伦理分寸和阅读冲击上会有什么不同？", "展开深层对照。", "reflection"),
            ],
        ),
    },
    {
        "id": "4.4",
        "stage": 4,
        "title": "综合书评与书单策展",
        "lens": "Stage 4 毕业",
        "objective": "产出结构完整的综合评述，并能为自己或他人设计下一步延伸阅读路径。",
        "skills": ["lit.writing", "lit.curation"],
        "min_review_chars": 220,
        "review_prompt": "以这段为切口，写一篇 220 字以上的综合短评，并在末尾给出一句「适合谁在什么状态下读、读完后建议接哪类书」的策展建议。",
        "genre_questions": _gq(
            [
                _q("q1", "如果只用一句话向还没读过这本书的人精准定位它的不可替代性，你会怎么说？", "拒绝宣传语腔，说出真实质地。", "comprehension"),
                _q("q2", "支撑你这个定位的最硬两处文本依据是什么？", "回到具体段落与技法。", "evidence"),
            ],
        ),
    },
]

LIT_EXAMS: list[dict] = [
    {
        "id": "0.exam",
        "stage": 0,
        "title": "Stage 0 结业考核 · 忠实细读与立据",
        "goal": "用你自选书目的一段完整节选，证明你已经能做到：概括不走样、引证落回原句、写出有自己判断的微短评。",
        "min_review_chars": 120,
        "requires_contrast": False,
        "questions": [
            _q("e1", "请用 2–3 句话忠实概括这段节选的核心内容与前后语境。", "不脑补原文没有的情节或观点。", "comprehension"),
            _q("e2", "你最核心的阅读判断是什么？它在原文哪两处细节得到支撑？", "必须明确呼应摘录原句。", "evidence"),
            _q("e3", "作者在这段里用了什么让你印象深刻的写法或表达顺序？", "哪怕只抓一个动作描写或一个论证转折。", "craft"),
        ],
        "review_prompt": "写一篇 120 字以上的 Stage 0 结业微短评，完整覆盖「内容脉络 + 原文依据 + 个人思考」。",
    },
    {
        "id": "1.exam",
        "stage": 1,
        "title": "Stage 1 结业考核 · 证据链与微细节",
        "goal": "在自选文本中精准剥离事实与推断，并抓出一处关键隐含细节。",
        "min_review_chars": 150,
        "requires_contrast": False,
        "questions": [
            _q("e1", "请分别列出本段中「原文明确陈述的事实」与「你的合理推断」。", "两者边界要清晰。", "comprehension"),
            _q("e2", "找出段内一处伏笔、暗示或情感转折点，说明原文是怎么埋下的。", "带原文词句锚点。", "evidence"),
            _q("e3", "转折前后或细节出现的瞬间，文本的节奏/语气发生了什么变化？", "从句法或信息密度看。", "craft"),
        ],
        "review_prompt": "写一篇 150 字以上的细读评述，至少嵌入两处原文引证。",
    },
    {
        "id": "2.exam",
        "stage": 2,
        "title": "Stage 2 结业考核 · 技法解剖",
        "goal": "用「视角站位—结构节奏—意象修辞」三件套，独立解剖你主线书目的一段高光片段。",
        "min_review_chars": 160,
        "requires_contrast": False,
        "questions": [
            _q("e1", "这段采用了什么叙事视角或论述站位？它带来了什么红利与限制？", "结合原句权限判断。", "craft"),
            _q("e2", "作者在哪里放慢或加速了节奏？核心意象或核心概念是如何贯穿的？", "指出具体段落位置。", "evidence"),
            _q("e3", "从读者角度看，这套技法组合最终达成了预期效果吗？有没有用力过猛之处？", "给出独立评估。", "reflection"),
        ],
        "review_prompt": "写一篇 160 字以上的纯技法分析短评，少谈个人喜恶，多拆写作机制。",
    },
    {
        "id": "3.exam",
        "stage": 3,
        "title": "Stage 3 结业考核 · 批判性思辨与跨体裁对照",
        "goal": "对主线节选做逆向审视，并与另一体裁展开一次有依据的对比。",
        "min_review_chars": 180,
        "requires_contrast": True,
        "questions": [
            _q("e1", "这段文本里有没有叙述盲区、论证跳步、或靠留白/反讽完成的潜台词？", "用原文裂隙或反差作证。", "reflection"),
            _q("e2", "作者在字面下真正想传递或隐藏的立场是什么？", "结合全文语境与细节。", "comprehension"),
            _q("e3", "对照你了解的另一种体裁（例如纪实 vs 奇幻 / 非虚构 vs 小说），两者处理这类主题的手段有何高下或互补？", "必须做跨体裁对照。", "craft"),
        ],
        "review_prompt": "写一篇 180 字以上的批判性对照短评，兼顾公允肯定、保留质疑与跨体裁反照。",
    },
    {
        "id": "4.exam",
        "stage": 4,
        "title": "Stage 4 毕业考核 · 互文视野与独立书评",
        "goal": "完成一篇具备互文视野、时代语境意识与书单策展力的综合文学评述。",
        "min_review_chars": 220,
        "requires_contrast": True,
        "questions": [
            _q("e1", "这段文本精准体现了本书的什么核心质地与时代语境？", "回到文本细节立据。", "evidence"),
            _q("e2", "它与另一部跨文本或跨体裁作品构成了怎样的互文对话或对比？", "写清互文对象与核心差异。", "reflection"),
            _q("e3", "整套技法与立场的优势与不可避免的局限分别在哪里？", "兼顾结构、语言与思想。", "craft"),
        ],
        "review_prompt": "写一篇 220 字以上的综合毕业书评，并在末尾附上一条具体的延伸阅读策展建议。",
    },
]

_UNIT_MAP = {u["id"]: u for u in LIT_UNITS}
_EXAM_MAP = {e["id"]: e for e in LIT_EXAMS}


def get_lit_unit_meta(unit_id: str) -> dict:
    uid = str(unit_id or "0.1")
    if uid in _UNIT_MAP:
        return copy.deepcopy(_UNIT_MAP[uid])
    if uid in _EXAM_MAP:
        return copy.deepcopy(_EXAM_MAP[uid])
    return copy.deepcopy(LIT_UNITS[0])


def get_lit_stage_for_unit(unit_id: str) -> int:
    uid = str(unit_id or "0.1")
    if "." in uid:
        head = uid.split(".", 1)[0]
        if head.isdigit():
            return max(0, min(4, int(head)))
    return 0


def genre_label(genre_id: str) -> str:
    return GENRE_MAP.get(str(genre_id or "free"), GENRE_MAP["free"])["label"]


STAGE_EXEMPLARS: dict[int, dict] = {
    0: {
        "stage": 0,
        "genre_tag": "纪实白描示例",
        "sample_excerpt": "老渡口的木船停在岸边，船夫把竹篙插进泥里，蹲在船头剥橘子。等客的几个人也不催，只各自盯着水面上的油花看。",
        "weak_example": "这一段写得很有画面感，让人很感动，体现出作者很会观察生活。",
        "strong_quote": "船夫把竹篙插进泥里，蹲在船头剥橘子。等客的几个人也不催",
        "strong_review": "作者没有用「悠闲」或「贫瘠」下定义，而是抓住「插进泥里」「剥橘子」和「也不催」三个克制动作，把渡口漫长又自洽的等待感直接推到读者面前，让人想到慢节奏小城里人与时间的相处方式。",
        "why_strong": [
            "文本抓准：忠实呈现船夫与等客者的安静关系，不脑补多余剧情。",
            "原文立据：直接锚定「插进泥里」「剥橘子」「也不催」三处原词。",
            "技法与思考：看出「用动作白描代替形容词抒情」的克制写法。",
        ],
    },
    1: {
        "stage": 1,
        "genre_tag": "事实与推断边界示例",
        "sample_excerpt": "她把借条折成两指宽，塞进铁皮饼干盒最底下，又顺手把几张过期车票压在上面，关灯时还回手试了一下门锁。",
        "weak_example": "她一定特别穷而且害怕被人偷东西，心里充满了对未来的绝望。",
        "strong_quote": "把借条折成两指宽，塞进铁皮饼干盒最底下，又顺手把几张过期车票压在上面",
        "strong_review": "原文只写了「折、塞、压、试门锁」一连串谨慎动作，并未直接交代她的经济状况；我们可以合理推断她对这张借条极度防备与在意，但不能直接脑补成「绝望」。作者靠连续动词把隐秘心理藏进动作顺序里。",
        "why_strong": [
            "事实与推断分明：明确区分原文写出的动作与读者读出的「防备心理」。",
            "证据链扎实：紧扣「两指宽」「饼干盒最底下」「过期车票」等微细节。",
        ],
    },
    2: {
        "stage": 2,
        "genre_tag": "视角与节奏镜头示例",
        "sample_excerpt": "在接下来三年里，镇上修了两座桥、换了三任镇长。直到那个雨夜，门铃响了第三声，他才终于从旧报纸里抬起头。",
        "weak_example": "时间过得真快，转眼三年就过去了，主角很淡定，渲染了悬念。",
        "strong_quote": "在接下来三年里，镇上修了两座桥、换了三任镇长。直到那个雨夜，门铃响了第三声",
        "strong_review": "第一句用短短二十多字快进三年公共变迁，第二句却突然放慢到「雨夜—门铃第三声—抬起头」的逐帧特写。这种极快与极慢的节奏反差，既暗示主角三年来精神停滞，又把所有张力瞬间压缩进门铃落下的那一秒。",
        "why_strong": [
            "技法镜头精准：拆出「概括快进 vs 动作特写」的节奏切换机制。",
            "效果分析到位：说明节奏反差如何同时服务人物状态与悬念制造。",
        ],
    },
    3: {
        "stage": 3,
        "genre_tag": "批判性怀疑与跨体裁对照示例",
        "sample_excerpt": "报告总结说「绝大多数居民对搬迁方案表示理解与配合」，只在末尾附注里小字提到：仍有十七户老人尚未在补偿单上签字。",
        "weak_example": "我觉得大部分人都同意了，只有少数老人固执，作者写得很客观。",
        "strong_quote": "报告总结说「绝大多数居民对搬迁方案表示理解与配合」，只在末尾附注里小字提到：仍有十七户老人尚未在补偿单上签字",
        "strong_review": "这段文字本身就藏着话语张力：正文用「绝大多数」营造一致感，却把「十七户老人未签字」放进末尾小字。若用非虚构统计报告写，重点在比例与流程；若用纪实文学去写，镜头则会追进那十七户门后沉默的理由——对比能看清「多数」二字如何遮蔽个体痛感。",
        "why_strong": [
            "逆向阅读敏锐：抓住正文总结与末尾附注之间的信息落差。",
            "跨体裁对照：清晰比较报告语言与纪实叙事在真实感上的差异。",
        ],
    },
    4: {
        "stage": 4,
        "genre_tag": "互文视野与综合书评示例",
        "sample_excerpt": "城市每天都在更新地图，可旧书店门口那块褪色的木牌依然挂在风里，像一枚拒绝被格式化的旧书签。",
        "weak_example": "城市变化很大，旧书店很怀旧，写得挺感人的。",
        "strong_quote": "那块褪色的木牌依然挂在风里，像一枚拒绝被格式化的旧书签",
        "strong_review": "作者将「褪色木牌」比作「拒绝被格式化的旧书签」，让传统纸本记忆与数字时代的「格式化」产生直接碰撞，呼应了现代城市文学里常见的「空间消逝与记忆留存」母题。不过全段偏重抒情隐喻，若能补一处书店经营的具体现实细节，质感会更立体。适合在需要沉淀阅读节奏时，接一本城市田野纪实对照着读。",
        "why_strong": [
            "互文与语言兼顾：点出核心隐喻的古今碰撞与母题谱系。",
            "批判平衡 + 策展：既肯定亮点又指明抒情单一的局限，并给出延伸书目方向。",
        ],
    },
}


def get_stage_exemplar(stage: int) -> dict:
    st = max(0, min(4, int(stage or 0)))
    return copy.deepcopy(STAGE_EXEMPLARS.get(st) or STAGE_EXEMPLARS[0])


def generate_literature_session(
    unit_id: str,
    book: dict | None = None,
    mode: str = "lesson",
    weak_items: list[dict] | None = None,
) -> dict:
    """按单元与书籍方向组装一次 10–15 分钟文学细读练习或阶段考核。"""
    uid = str(unit_id or "0.1")
    is_exam = (mode == "exam") or uid.endswith(".exam")
    if is_exam:
        st = get_lit_stage_for_unit(uid)
        spec = copy.deepcopy(_EXAM_MAP.get(f"{st}.exam") or LIT_EXAMS[0])
        questions = copy.deepcopy(spec["questions"])
        lens = "阶段综合考核"
        objective = spec["goal"]
    else:
        spec = copy.deepcopy(_UNIT_MAP.get(uid) or LIT_UNITS[0])
        g = str((book or {}).get("genre") or "free")
        gq = spec.get("genre_questions") or {}
        questions = copy.deepcopy(gq.get(g) or gq.get("default") or [])
        lens = spec["lens"]
        objective = spec["objective"]

    g_id = str((book or {}).get("genre") or "free")
    if g_id not in GENRE_MAP:
        g_id = "free"

    # 分体裁细读脚手架（与 LIT_GENRES / GENRE_MAP 严格对齐）
    genre_scaffolds = {
        "documentary": ["现场白描与一手细节的抓准度", "叙述者的克制距离与多方信源张力", "留白与收束如何承载现实重量"],
        "nonfiction": ["核心论点与隐含前提", "论据类型与边界条件", "可质疑的反例或替代解释"],
        "fantasy": ["核心设定（Novum）的内部推演规则", "POV 视点切换与伏笔的延迟释放", "架空设定如何制造人物/伦理冲突"],
        "fiction": ["叙事视角与可靠度", "人物动作/潜台词与心理反差", "情节节奏与留白转折"],
        "classic": ["核心意象母题与句法停顿节奏", "潜台词与多声部复调张力", "时代语境与当代重读的缝隙"],
        "essay": ["观察切入点与语气克制度", "细节白描如何承载立场", "结构收束与余味"],
        "free": ["文本核心主张/冲突", "最关键的 2 处原文证据", "作者技法如何服务表达"],
    }
    stage_num = int(spec["stage"])
    scaffold_steps = list(genre_scaffolds.get(g_id) or genre_scaffolds["free"])

    reminders = []
    for wk in (weak_items or [])[:3]:
        p = str(wk.get("prompt") or "").strip()
        if p:
            reminders.append(p)

    # 短板靶向小关卡：若有历史短板，在动笔前提示针对性自检要求
    weak_gate_prompt = (
        f"本轮靶向补弱：上次在「{reminders[0]}」扣分，动笔前请先在摘句里标出直接支撑该点的原话。"
        if reminders else ""
    )
    # Stage 3–4 开启跨文本对比阅读提示
    contrast_prompt = (
        "高阶跨文本对比：可在本段之外补充另一部作品/另一章节的对照片段，比较两者在视角、节奏或论证技法上的差异。"
        if stage_num >= 3 else ""
    )

    return {
        "course": "literature",
        "unit_id": spec["id"],
        "stage": stage_num,
        "mode": "exam" if is_exam else "lesson",
        "title": spec["title"],
        "lens": lens,
        "objective": objective,
        "genre": g_id,
        "genre_label": genre_label(g_id),
        "genre_focus_hint": GENRE_MAP[g_id]["focus_hint"],
        "genre_scaffold": scaffold_steps,
        "weak_gate_prompt": weak_gate_prompt,
        "contrast_prompt": contrast_prompt,
        "book": copy.deepcopy(book) if book else None,
        "min_review_chars": int(spec.get("min_review_chars") or 80),
        "requires_contrast": bool(spec.get("requires_contrast", False) or stage_num >= 3),
        "questions": questions,
        "review_prompt": spec.get("review_prompt") or "写下你的微短评。",
        "weak_reminders": reminders,
        "skills": list(spec.get("skills") or []),
        "stage_exemplar": get_stage_exemplar(stage_num),
    }
