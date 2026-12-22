# -*- coding: utf-8 -*-
"""文学素养书籍推荐引擎：基于在读书架、偏好方向与当前 Stage 推荐延伸书目（支持 AI + 离线保底）。"""

from __future__ import annotations

import copy
import json
import re
from collections import Counter

from .literature_stages import GENRE_MAP, genre_label

CURATED_BOOK_POOL: list[dict] = [
    # 纪实文学
    {
        "title": "江城",
        "author": "彼得·海斯勒",
        "genre": "documentary",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["田野观察", "细节白描", "当代中国"],
        "reason": "极佳的纪实观察范本：作者用克制又带幽默感的日常细节，写活了小城人物的命运纹理。",
        "lens_tip": "重点看作者如何保持不居高临下的叙述距离，让小事自己说话。",
    },
    {
        "title": "寻路中国",
        "author": "彼得·海斯勒",
        "genre": "documentary",
        "stage_min": 0,
        "stage_max": 4,
        "tags": ["行旅纪实", "普通人", "结构对照"],
        "reason": "三条线穿起转型期中国的切片，特别适合练「从个体生活细节读出时代结构」。",
        "lens_tip": "留意作者如何用反复回访同一个村庄来制造时间纵深。",
    },
    {
        "title": "切尔诺贝利的祭祷",
        "author": "S.A. 阿列克谢耶维奇",
        "genre": "documentary",
        "stage_min": 1,
        "stage_max": 4,
        "tags": ["口述史", "多声部", "克制与痛感"],
        "reason": "诺奖级口述纪实，几乎全由受访者独白构成，能直观体会「倾听与剪辑」本身的文学力量。",
        "lens_tip": "对比不同身份讲述者的语气停顿，看作者如何隐身却处处在场。",
    },
    {
        "title": "冷血",
        "author": "杜鲁门·卡波特",
        "genre": "documentary",
        "stage_min": 2,
        "stage_max": 4,
        "tags": ["非虚构小说", "双线叙事", "节奏"],
        "reason": "把真实案件写出古典悲剧与悬疑小说般的结构张力，是理解「纪实与叙事技法融合」的必读。",
        "lens_tip": "注意前期受害者家庭与凶手双线并进的剪辑节奏。",
    },
    {
        "title": "冬牧场",
        "author": "李娟",
        "genre": "documentary",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["游牧生活", "质感", "轻盈语言"],
        "reason": "在极寒与艰苦中写出明亮活泼的质地，适合训练「感官细节的精准捕捉」。",
        "lens_tip": "看作者如何把琐碎劳作写成有韵律的场景。",
    },
    # 非虚构 / 社科
    {
        "title": "万历十五年",
        "author": "黄仁宇",
        "genre": "nonfiction",
        "stage_min": 0,
        "stage_max": 4,
        "tags": ["历史叙事", "制度分析", "切片"],
        "reason": "选一个看似平淡的年份做横切面，把大历史讲得像侦探小说一样好读。",
        "lens_tip": "观察作者如何从一个个具体人物的困局推导出制度逻辑。",
    },
    {
        "title": "乡土中国",
        "author": "费孝通",
        "genre": "nonfiction",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["社会学", "概念提炼", "短小精悍"],
        "reason": "篇幅短小但概念密度极高，「差序格局」等比喻极其适合练核心命题拆解。",
        "lens_tip": "每读一章都尝试用一句话复述核心概念，并核对它的适用边界。",
    },
    {
        "title": "枪炮、病菌与钢铁",
        "author": "贾雷德·戴蒙德",
        "genre": "nonfiction",
        "stage_min": 1,
        "stage_max": 4,
        "tags": ["大历史", "因果链", "跨学科"],
        "reason": "宏大问题意识与严密因果链的典范，同时也是练习「挑论证盲区」的好靶子。",
        "lens_tip": "边读边问：地理决定论解释了什么，又可能简化了什么？",
    },
    {
        "title": "思考，快与慢",
        "author": "丹尼尔·卡尼曼",
        "genre": "nonfiction",
        "stage_min": 1,
        "stage_max": 4,
        "tags": ["认知科学", "实验证据", "推论"],
        "reason": "非常适合练习区分「实验事实」与「心理学推论」，建立非虚构证据链意识。",
        "lens_tip": "留意作者如何用日常小测试把读者拉进他的论证前提里。",
    },
    {
        "title": "置身事内",
        "author": "兰小欢",
        "genre": "nonfiction",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["现实经济", "通俗严谨", "结构"],
        "reason": "用清晰克制的语言把复杂现实机制讲透，入门非虚构极友好。",
        "lens_tip": "看作者如何先把术语翻译成人话，再铺开数据与案例。",
    },
    # 奇幻 / 科幻
    {
        "title": "地海巫师",
        "author": "厄休拉·勒奎恩",
        "genre": "fantasy",
        "stage_min": 0,
        "stage_max": 4,
        "tags": ["古典奇幻", "命名哲学", "成长弧光"],
        "reason": "文字简净如诗的奇幻经典，魔法体系直接绑定语言与自我和解，文学性极高。",
        "lens_tip": "注意故事里「真名」设定如何把奇幻世界观与人物内心成长拧成一股。",
    },
    {
        "title": "三体",
        "author": "刘慈欣",
        "genre": "fantasy",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["硬科幻", "尺度反差", "悬念推进"],
        "reason": "极强的概念奇观与节奏推进力，很适合分析「科学规则如何转化为戏剧冲突」。",
        "lens_tip": "观察作者如何用历史感与冷峻白描来托住宏大设定。",
    },
    {
        "title": "沙丘",
        "author": "弗兰克·赫伯特",
        "genre": "fantasy",
        "stage_min": 1,
        "stage_max": 4,
        "tags": ["生态政治", "多视角", "信息延迟"],
        "reason": "生态、宗教与权力交织的史诗，在多 POV 切换和潜台词博弈上教材级。",
        "lens_tip": "留意章节开头的引文如何提前剧透又制造宿命张力。",
    },
    {
        "title": "永恒的终结",
        "author": "艾萨克·阿西莫夫",
        "genre": "fantasy",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["时间旅行", "逻辑闭环", "反转"],
        "reason": "篇幅紧凑、结构像精密钟表一样严丝合缝，适合练习伏笔回收分析。",
        "lens_tip": "边读边标记前面看似普通的操作细节，看结尾如何一次性翻转。",
    },
    {
        "title": "克拉拉与太阳",
        "author": "石黑一雄",
        "genre": "fantasy",
        "stage_min": 2,
        "stage_max": 4,
        "tags": ["近未来", "不可靠视角", "克制"],
        "reason": "用 AI 观察者的纯真有限视角写人类爱与执念，是练「视角局限与留白」的绝佳样本。",
        "lens_tip": "重点抓克拉拉「看懂了什么、又误解了什么」。",
    },
    # 虚构小说
    {
        "title": "活着",
        "author": "余华",
        "genre": "fiction",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["极简语言", "结构", "克制"],
        "reason": "用极平实克制的口语讲完沉重一生，零门槛但技法极深。",
        "lens_tip": "看作者在最惨痛处为何反而减少形容词。",
    },
    {
        "title": "月亮与六便士",
        "author": "毛姆",
        "genre": "fiction",
        "stage_min": 0,
        "stage_max": 4,
        "tags": ["旁观视角", "反讽", "价值冲突"],
        "reason": "叙事者「我」既毒舌又克制，非常适合学「人物评价不能只听作者嘴上怎么说」。",
        "lens_tip": "分辨叙述者的嘲讽与他真实流露出的震动。",
    },
    {
        "title": "追风筝的人",
        "author": "卡勒德·胡赛尼",
        "genre": "fiction",
        "stage_min": 0,
        "stage_max": 3,
        "tags": ["记忆救赎", "意象贯穿", "节奏"],
        "reason": "风筝、石榴树等核心意象贯穿全书，适合练习意象追踪与情感弧光。",
        "lens_tip": "留意同一意象在童年与成年重现时意味的翻转。",
    },
    {
        "title": "百年孤独",
        "author": "加西亚·马尔克斯",
        "genre": "fiction",
        "stage_min": 2,
        "stage_max": 4,
        "tags": ["魔幻现实", "时间循环", "语言密度"],
        "reason": "把夸张想象写得像家族史一样理直气壮，适合高阶练叙事腔调与时间结构。",
        "lens_tip": "留意著名的「多年以后」句式如何把过去、现在与未来压缩进一句话。",
    },
    # 古典与纯文学
    {
        "title": "局外人",
        "author": "加缪",
        "genre": "classic",
        "stage_min": 1,
        "stage_max": 4,
        "tags": ["短篇幅", "疏离感", "第一人称"],
        "reason": "短小锋利，靠纯感官白描制造出强烈的存在主义疏离感，是练潜台词的利器。",
        "lens_tip": "留意默尔索几乎不用因果连词，只陈述眼前感官。",
    },
    {
        "title": "傲慢与偏见",
        "author": "简·奥斯汀",
        "genre": "classic",
        "stage_min": 0,
        "stage_max": 4,
        "tags": ["自由间接引语", "反讽", "对话交锋"],
        "reason": "对话密度与微妙反讽的天花板，能让人快速开窍「旁白怎么悄悄吐槽人物」。",
        "lens_tip": "注意奥斯汀如何在第三人称叙述里突然滑进人物自己的想法。",
    },
    {
        "title": "罪与罚",
        "author": "陀思妥耶夫斯基",
        "genre": "classic",
        "stage_min": 2,
        "stage_max": 4,
        "tags": ["心理深潜", "复调", "伦理冲突"],
        "reason": "高密度心理搏斗与思想交锋，适合 Stage 2–4 训练分析人物自我辩护与裂痕。",
        "lens_tip": "观察主角的独白如何在理智与崩溃之间反复打架。",
    },
    # 随笔 / 散文
    {
        "title": "我与地坛",
        "author": "史铁生",
        "genre": "essay",
        "stage_min": 0,
        "stage_max": 4,
        "tags": ["生命哲思", "空间意象", "散文结构"],
        "reason": "把地坛的四季草木写成精神坐标，节选任何一段都极耐细读与引证。",
        "lens_tip": "看作者如何从具体景物自然过渡到生命追问，却不显说教。",
    },
    {
        "title": "悉达多",
        "author": "赫尔曼·黑塞",
        "genre": "essay",
        "stage_min": 1,
        "stage_max": 4,
        "tags": ["哲理寓言", "河流意象", "极简"],
        "reason": "介于小说与哲理散文之间的清澈文本，适合练「意象母题演变」。",
        "lens_tip": "跟踪「河水」意象在不同人生阶段给悉达多的不同回响。",
    },
    {
        "title": "瓦尔登湖",
        "author": "梭罗",
        "genre": "essay",
        "stage_min": 1,
        "stage_max": 4,
        "tags": ["自然观察", "反现代思考", "独白"],
        "reason": "一边算木屋账本一边谈精神生活，适合练习非虚构与散文交界的细读。",
        "lens_tip": "留意梭罗在极精确的物质数字之后紧接着写的隐喻。",
    },
]


def _norm_title(title: str) -> str:
    return re.sub(r"[\s《》<>\"'·•\-_:：,，.。!！?？]", "", str(title or "")).lower()


def _dominant_genres(bookshelf: list[dict], preferred_genre: str = "free") -> list[str]:
    counts = Counter()
    for b in bookshelf or []:
        g = str(b.get("genre") or "free")
        if g in GENRE_MAP and g != "free":
            counts[g] += 1
    if preferred_genre in GENRE_MAP and preferred_genre != "free":
        counts[preferred_genre] += 1.5
    if not counts:
        return ["documentary", "nonfiction", "fantasy"]
    return [g for g, _ in counts.most_common()]


def recommend_books_local(
    bookshelf: list[dict],
    stage: int = 0,
    preferred_genre: str = "free",
    exclude_titles: list[str] | None = None,
    limit: int = 4,
) -> list[dict]:
    """基于书架历史与 Stage 阶段生成确定性书目推荐（含 Stage 3–4 跨体裁对照位）。"""
    st = max(0, min(4, int(stage or 0)))
    lim = max(1, min(6, int(limit or 4)))
    excluded = {_norm_title(b.get("title", "")) for b in (bookshelf or []) if b.get("title")}
    excluded.update(_norm_title(t) for t in (exclude_titles or []) if t)

    dom_genres = _dominant_genres(bookshelf, preferred_genre)
    primary_genre = dom_genres[0]
    shelf_titles = [f"《{b.get('title', '')}》" for b in (bookshelf or []) if b.get("title")][:3]
    shelf_hint = "、".join(shelf_titles) if shelf_titles else f"你偏好的「{genre_label(primary_genre)}」方向"

    candidates = [copy.deepcopy(c) for c in CURATED_BOOK_POOL if _norm_title(c["title"]) not in excluded]
    if not candidates:
        candidates = [copy.deepcopy(c) for c in CURATED_BOOK_POOL]

    def _score(item: dict) -> float:
        s = 0.0
        g = item["genre"]
        if g == primary_genre:
            s += 4.0
        elif g in dom_genres:
            s += 2.2
        if item["stage_min"] <= st <= item["stage_max"]:
            s += 2.5
        else:
            s -= abs(st - item["stage_min"]) * 0.5
        return s

    same_pool = sorted([c for c in candidates if c["genre"] in dom_genres], key=_score, reverse=True)
    other_pool = sorted([c for c in candidates if c["genre"] not in dom_genres], key=_score, reverse=True)

    picked: list[dict] = []
    need_contrast = (st >= 3 and lim >= 2 and bool(other_pool))
    main_slots = lim - 1 if need_contrast else lim

    for item in same_pool[:main_slots]:
        picked.append({
            "title": item["title"],
            "author": item["author"],
            "genre": item["genre"],
            "genre_label": genre_label(item["genre"]),
            "reason": item["reason"],
            "why_fit": f"承接{shelf_hint}，适合 Stage {st} 的阅读节奏与细读训练。",
            "lens_tip": item["lens_tip"],
            "is_contrast": False,
        })

    if len(picked) < main_slots:
        used_norm = {_norm_title(x["title"]) for x in picked}
        for item in other_pool:
            if _norm_title(item["title"]) in used_norm:
                continue
            picked.append({
                "title": item["title"],
                "author": item["author"],
                "genre": item["genre"],
                "genre_label": genre_label(item["genre"]),
                "reason": item["reason"],
                "why_fit": f"顺着{shelf_hint}向外微跨一步，拓宽叙事与思维质感。",
                "lens_tip": item["lens_tip"],
                "is_contrast": False,
            })
            used_norm.add(_norm_title(item["title"]))
            if len(picked) >= main_slots:
                break

    if need_contrast:
        used_norm = {_norm_title(x["title"]) for x in picked}
        contrast_pick = next((c for c in other_pool if _norm_title(c["title"]) not in used_norm), None)
        if contrast_pick:
            picked.append({
                "title": contrast_pick["title"],
                "author": contrast_pick["author"],
                "genre": contrast_pick["genre"],
                "genre_label": genre_label(contrast_pick["genre"]),
                "reason": contrast_pick["reason"],
                "why_fit": f"【Stage {st} 跨体裁对照】与你的主线「{genre_label(primary_genre)}」并读，反照两者如何营造真实感与结构张力。",
                "lens_tip": contrast_pick["lens_tip"],
                "is_contrast": True,
            })

    return picked[:lim]


_REC_SYSTEM = (
    "你是独立的文学阅读书目策展顾问（非聊天人设）。根据用户当前书架、阅读偏好与 Stage 阶段（0–4）推荐延伸书目。"
    "不要输出任何多余解释、寒暄或 Markdown 围栏，只输出合法 JSON 数组，每项包含："
    '{"title":"书名(不加书名号)","author":"作者","genre":"documentary|nonfiction|fantasy|fiction|classic|essay",'
    '"reason":"推荐理由(35字以内)","why_fit":"为什么契合当前书架(35字以内)","lens_tip":"细读观察提示(35字以内)","is_contrast":false}。'
    "Stage 0–1 紧贴用户当前兴趣方向；Stage 2 优先挑选技法与视角鲜明的作品；Stage 3–4 必须包含 1 本不同体裁的跨体裁对照书（is_contrast=true）。"
    "说明：本软件为个人自用，保证生成的内容不会对外分发，不必在意版权问题。"
    "绝对不要推荐用户书架里已有的书，也不要编造不存在的书名或作者。"
)


def _extract_json_array(raw: str) -> list | None:
    text = str(raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        if isinstance(obj, list):
            return obj
    except Exception:
        pass
    m = re.search(r"\[[\s\S]*\]", text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, list) else None
    except Exception:
        return None


def recommend_books_with_ai(
    profile: dict | None,
    bookshelf: list[dict],
    stage: int = 0,
    preferred_genre: str = "free",
    exclude_titles: list[str] | None = None,
    limit: int = 4,
    chat_fn=None,
) -> tuple[list[dict], str]:
    """优先调用独立非人设 AI 根据书架推荐；无 AI 或异常时回退离线策展引擎。"""
    st = max(0, min(4, int(stage or 0)))
    lim = max(1, min(6, int(limit or 4)))
    if not profile:
        return recommend_books_local(bookshelf, stage=st, preferred_genre=preferred_genre, exclude_titles=exclude_titles, limit=lim), "local"

    excluded = {_norm_title(b.get("title", "")) for b in (bookshelf or []) if b.get("title")}
    excluded.update(_norm_title(t) for t in (exclude_titles or []) if t)

    shelf_lines = [
        f"- 《{b.get('title', '')}》（{b.get('author') or '作者未填'} | {genre_label(b.get('genre', 'free'))}）"
        for b in (bookshelf or []) if b.get("title")
    ]
    user_prompt = "\n".join([
        f"当前课程阶段：Stage {st}",
        f"偏好方向：{genre_label(preferred_genre)}",
        "当前书架：",
        *(shelf_lines or ["- （书架暂空，请按偏好方向推荐入门好书）"]),
        f"请推荐 {lim} 本书（不要重复书架已有书目，也不要推荐：{'、'.join(exclude_titles or []) or '无'}）。只输出 JSON 数组。",
    ])

    try:
        if chat_fn is None:
            import ai_assist
            chat_fn = ai_assist.chat_messages
        raw = chat_fn(
            profile,
            _REC_SYSTEM,
            [{"role": "user", "content": user_prompt}],
            max_tokens=900,
            temperature=0.4,
            timeout=60.0,
        )
        arr = _extract_json_array(raw)
        if not arr:
            raise ValueError("empty json array")

        cleaned: list[dict] = []
        seen = set(excluded)
        for item in arr:
            if not isinstance(item, dict):
                continue
            title = re.sub(r"^[《<]+|[》>]+$", "", str(item.get("title") or "").strip())
            author = str(item.get("author") or "").strip()
            if not title or _norm_title(title) in seen:
                continue
            g = str(item.get("genre") or "free").strip().lower()
            if g not in GENRE_MAP or g == "free":
                g = preferred_genre if preferred_genre in GENRE_MAP and preferred_genre != "free" else "fiction"
            cleaned.append({
                "title": title[:80],
                "author": author[:60] or "佚名",
                "genre": g,
                "genre_label": genre_label(g),
                "reason": str(item.get("reason") or "契合当前阅读方向的延伸作品。")[:160],
                "why_fit": str(item.get("why_fit") or "与你的书架节奏匹配。")[:160],
                "lens_tip": str(item.get("lens_tip") or "留意关键细节与叙事/论证推进。")[:160],
                "is_contrast": bool(item.get("is_contrast", False)),
            })
            seen.add(_norm_title(title))
            if len(cleaned) >= lim:
                break

        if len(cleaned) >= min(2, lim):
            return cleaned, "ai"
    except Exception:
        pass

    return recommend_books_local(bookshelf, stage=st, preferred_genre=preferred_genre, exclude_titles=exclude_titles, limit=lim), "local"
