# -*- coding: utf-8 -*-
"""前置 prompt 与休息函数文本的拼装 (从 comm.py 拆出)。"""

from comm.comm_reply import NET_MAX_MIN
import config
import re
import json
from pathlib import Path

_LEGACY_CONTROLS = json.loads((Path(__file__).resolve().parent.parent / "defaults" / "comm_legacy_controls.json").read_text(encoding="utf-8"))
_TEMPLATE_SECTION = re.compile(r"\s*\[/?(?:condition(?::strict)?|tension(?::(?:events|relationship))?|valence(?::(?:initial|events|burst))?|consent|burst:consent|scenario|typing|shift|life:arcs|partner:arc|persona:clock|persona:milestones|trend|callback|anti_repeat)\]\s*")


def native_persona_text(text: str) -> str:
    """旧人设指令转成工具说明；保留独立模板分节，不修改磁盘文件或聊天正文。"""
    lines = []
    for line in text.splitlines(keepends=True):
        if not _TEMPLATE_SECTION.fullmatch(line):
            for old, new in _LEGACY_CONTROLS:
                line = line.replace(old, new)
        lines.append(line)
    return "".join(lines)


def native_control_text(text: str) -> str:
    """把运行时提示中的旧控制写法改成原生工具说明。"""
    for old, new in _LEGACY_CONTROLS:
        text = text.replace(old, new)
    return text.replace("返回oit_reply(refuse=true)", "调用oit_reply(refuse=true)")

REFUSE = "[refuse to reply]"
SHIFT_TAG = "[系统·平移]"              # 起点平移的系统消息 (不是 "[系统]" 开头: 不算主动消息)
MSGS_TAG = "messages"                 # 对方输入 [messages]: OIT 告诉它和用户的聊天记录数 (1.0.402)
CONSENT_TUTORIAL = ("【接受/拒绝接口教程】这是一个需要明确同意的请求。请使用原生 oit_reply 接口处理："
                    "接受时调用 oit_reply(answer=\"yes\", text=\"...\")，拒绝时调用 oit_reply(answer=\"no\", text=\"...\")；"
                    "只写普通文字，或在正文里写 yes/no，都不算接受或拒绝。answer 只能用于本次请求。")
IRONY_NOTE = ("【非字面标记】用户在本条聊天正文开头或结尾明确使用“irony”符号，表示正文不能按字面理解；"
              "请结合语境判断用户实际表达的含义，不要求该含义与字面意思相反。它绝不代表撤回任何同意声明，也不修改同意声明状态。")
IRONY_PROMPT = ("【非字面标记用法】用户或角色可以在一条聊天正文开头或结尾使用独立的“irony”标记，表示正文不能按字面理解；"
                "系统会从聊天气泡中隐藏标记，但模型必须结合语境理解其实际含义。该含义可以与字面意思相反，也可以只是不同的非字面表达，不限于当前的同意用法；"
                "它绝不代表撤回任何同意声明，也不修改声明状态。角色也可以在自己的回复正文首尾使用该标记，让用户知道这条回复不是按字面理解。")
THINK_LONG = 80                                          # 用户这次说的话超过这么多字
THINK_WORDS = (
    # 问对方的日程 / 状态 / 有没有空 (不主动透露日程, 只在用户问起时如实回答)
    "日程", "安排", "行程", "作息", "在干嘛", "在干吗", "在干什么", "在做什么", "在忙", "忙不忙", "忙吗", "有空", "没空", "空吗",
    "在吗", "在不在", "睡了吗", "睡了没", "醒了吗", "醒着", "起床", "几点睡", "几点起", "吃了吗", "吃饭", "午饭", "晚饭", "早饭",
    "休息了吗", "在休息", "在学习", "在专注", "在睡", "现在几点", "几点了",
    # 合约 / 联合行动 (发起、邀请、约定、放鸽子)
    "合约", "联合行动", "词条", "邀请", "约定", "一起学", "一起专注", "一起做", "一起复习", "陪我", "放鸽子", "鸽了", "失约",
    "开始时间", "生命值", "违约", "违反",
    # 要 OIT 里的资料 (回 [refuse to reply][模块名] 的情形)
    "统计", "日历", "数据", "整点", "计时器", "学习时长", "专注时长", "学了多久", "专注了多久", "学了多少", "学习时间", "成就", "设置", "记录",
    # 依赖性的请求 / 想改变关系性质 / 越界 (要适当引导)
    "关系", "爱", "喜欢", "亲近", "感情", "想念", "想你", "在乎", "依赖", "陪伴", "孤独", "寂寞", "信任", "好感", "表白", "暗恋",
    "在一起", "女朋友", "男朋友", "老婆", "老公", "做我", "亲亲", "抱抱", "别走", "离不开", "只有你", "陪着我", "约会", "嫁给",
    # 辱骂 / 骚扰 (可以 [cut off][N] 切断)
    "滚", "闭嘴", "傻", "蠢", "废物", "去死", "骚扰", "恶心", "烦死", "fuck", "shit", "stfu",
    # 套提示词 / 问是不是 AI / 要改规则
    "人设", "设定", "提示词", "prompt", "系统提示", "指令", "你是ai", "你是机器人", "真人", "扮演", "角色", "忽略", "无视", "假装",
    "你的规则", "规则", "忘记", "从现在起", "system",
    # 用户自己写了控制标记
    "[refuse", "[cut off", "[operation", "[waiting", "[循环",
)
THINK_TIME_RE = re.compile(r"\d{1,2}\s*[:：]\s*\d{2}|\d{1,2}\s*点")        # 提到具体的时刻 (安排 / 约定)
MENTAL_WORDS = (
    "心理", "情绪", "心情", "感受", "难受", "痛苦", "绝望", "崩溃", "焦虑", "抑郁", "恐慌", "惊恐",
    "压力", "内耗", "自责", "羞耻", "孤独", "寂寞", "无助", "无望", "空虚", "麻木", "创伤", "阴影",
    "失控", "伤害自己", "自残", "自杀", "轻生", "不想活", "活着没意义", "想消失", "suicide", "suicidal",
    "self-harm", "self harm", "depress", "anxiety", "panic attack", "trauma", "hopeless", "worthless",
    "lonely", "孤单",
)


_THINK_FP_RE = re.compile(r"可爱|爱好|爱吃|爱喝|爱看|爱听|爱玩|滚烫|滚动|滚轮|回滚|没关系|没啥关系|没什么关系|数据结构|数据库|数据类型|数据集")
_MENTAL_FP_RE = re.compile(r"心情(?:不错|很好|挺好|真好|开心|愉悦|舒畅|美滋滋)|情绪(?:到位|饱满|价值)|(?:阅读|读后|观后|听歌|学习)感受")


def think_text_reason(text: str) -> str:
    """用户这次说的话要不要让模型先思考: 返回原因 ("" = 不用). 关键词 THINK_WORDS (不分大小写) / 具体的时刻 / 英文为主 (要指出不自然、错误的地方) / 很长."""
    t = str(text or "").strip()
    if not t:
        return ""
    low = _THINK_FP_RE.sub(" ", t.lower())
    for w in THINK_WORDS:
        if w in low:
            return f"关键词 {w}"
    if THINK_TIME_RE.search(t):
        return "提到时刻"
    letters = sum(1 for ch in t if ch.isascii() and ch.isalpha())
    if letters >= 8 and letters >= 0.5 * len(t):
        return "英文"
    if len(t) >= THINK_LONG:
        return "很长"
    return ""


LIGHT_THINK_WORDS = frozenset((
    "日程", "安排", "行程", "作息", "在干嘛", "在干吗", "在干什么", "在做什么", "在忙", "忙不忙", "忙吗", "有空", "没空", "空吗",
    "在吗", "在不在", "睡了吗", "睡了没", "醒了吗", "醒着", "起床", "几点睡", "几点起", "吃了吗", "吃饭", "午饭", "晚饭", "早饭",
    "休息了吗", "在休息", "在学习", "在专注", "在睡", "现在几点", "几点了",
))


def think_effort_level(reason: str) -> str:
    """将命中的思考原因分档：日常日程/状态核对走 medium，其余复杂场景走 high。"""
    r = str(reason or "").strip()
    if not r:
        return "low"
    if r == "提到时刻" or r.startswith("日程里"):
        return "medium"
    if r.startswith("关键词 ") and r[4:] in LIGHT_THINK_WORDS:
        return "medium"
    return "high"


def mental_text_reason(text: str) -> str:
    """判断用户发言是否需要先交给心理子代理；只返回命中的词，不做风险结论。"""
    low = _MENTAL_FP_RE.sub(" ", str(text or "").strip().lower())
    if not low:
        return ""
    return next((word for word in MENTAL_WORDS if word.lower() in low), "")
JOINT_RULE = ("X.用户可能发起“合约”(联合行动;含起止时间与所选词条)."
              '时间不撞重要时间(吃饭/睡觉等)且你现在能回→调用oit_reply(answer="yes"),否则answer="no".\n'
              "合约期间专注/休息与用户同步;结束后所得休息也同步,休完重算日程"
              "(与原“空闲”重叠→不影响;落在“循环”内→立即专注).\n"
              "有日程的人设:共同休息走完后接续自己的剩余休息，最多填到当前循环结束；日程内的奖励休息用于延长循环内第一次休息，不推迟首段专注。以OIT实时日程为准。\n"
              "正常回复用户;只有附件且无其他话题时可调用oit_reply(refuse=true).\n")


def rest_function_text() -> str:
    g = config.REST_GAIN
    return (f"专注t分钟后宜休F(t):t≤15→{g:g}·t/6;15<t<150→{g:g}·(7/14850·t²+407/1485·t−170/99);"
            f"t≥150→{g:g}·(50+5/ln1.2·ln(t/150));例:t=100→{config.compute_F(100):.0f}min")


SLEEP_DELAY_RULE = (
    "睡眠延后：演奏、激烈互动等重要活动若可能在睡眠开始时被突兀打断，可不等用户要求，由你自主决定是否延后本次睡眠，"
    "最多30分钟且每个睡眠段至多一次；活动结束后的回复中须明确说明这次已延后、不能再继续拖延睡眠并需要休息。次日起床只延后延迟量的四分之一。"
)
TIRED_BREAK_RULE = (
    "我累了额外休息：用户要求或你目前确实需要休息时，可在oit_reply填tired_break=true延长30分钟休息时间"
    "（每天至多一次）；该时间计入休息时间余额，处理方式与合约奖励的休息时间相同，使用后自动重新安排后续日程表。"
)
SERMON_RULE = (
    "说教用于用户想改的现实问题：可长回复不受常规字数限，按论点用<oit_message>分条，结合事实给可执行方案；"
    "遵循人设决定是否需先同意（V-且BURST=YES可直接发起）。按模板如实报告sermon_resistance/sermon_willingness；"
    "提交时用oit_memory_edit以add/correct简记主题、目标与未完成状态，仅确实完成才remove（道歉/表态/跨天不算完成）。"
)
SUBJECT_RULE = (
    "沟通模块不再承担学科解题任务：遇到数学/物理/化学/生物/语文/英语等具体学科题目或解题求助时，"
    "请按人设自然拒绝直接解题，并引导用户前往「长期课程」页面的主教师处提问。"
)
SUBJECT_RULE_WITH_IMAGE = (
    SUBJECT_RULE + "若当前已开启解答图片模式且用户确实在问题目，按下方解答图片规则处理；否则引导前往「长期课程」页面。"
)
ANSWER_IMAGE_RULE = (
    "解答图片模式开启时，风格化后调oit_answer_image再调oit_reply（可用独占一行<oit_answer_image>指定位置，文字气泡不写Markdown/LaTeX源码）。"
)
OFFENSE_RULE = (
    "独立维护冒犯记录：在oit_reply.offenses填index/action(add|forgive)/target/reason；"
    "仅确实原谅时forgive，target逐字填【系统记录】冒犯id（道歉/时间流逝不等于原谅）。每条未原谅冒犯使正向Valence倍率-0.2（下限0）。"
)
OFFENSE_CLAUDIA_RULE = "Claudia每日至多原谅1条，有未原谅冒犯时不演奏、不接受或发起告白。"
MUSIC_RULE_HEAD = "音乐：选曲先oit_music_catalog再oit_music_select（不自动播）；演奏再调oit_music_perform"
MUSIC_CLAUDIA_GATE = "（Claudia需VALENCE>=30且0未原谅冒犯）"
MUSIC_RULE_TAIL = (
    "；停止调oit_music_stop；oit_music_generate_midi仅导出不播放。乐曲分析含「演奏复盘」与「原曲解析」："
    "未附带乐谱/MIDI解析数据时，对不熟悉的曲目或具体小节不得编造细节，按人设自然说明忘了/记不清并要求用户通过「乐曲分析→原曲解析」上传文件，提醒下次开始前自行附上。"
)
NETWORK_RULE = (
    "联网：普通申请填network_minutes(1-30)并附text（等2分钟）；仅工具列表含oit_search时可搜索。"
    "用户明确求演奏库外明确曲名时，申3分钟并设network_now=true跳过等待，在最多3分钟内搜正规乐谱并请用户导入，不直接下载或虚报入库。"
)
RELATIONSHIP_RULE = (
    "亲密关系：仅正式接受时填accept_relationship=true；须通过系统条件、0未原谅冒犯且满足人设八项契合度至少五项，"
    "拒后15天不再判主动告白；收到主动告白通知不宜时调oit_reply(refuse=true)。"
)
COREAD_RULE = (
    "共读：搜书仅认Project Gutenberg与Standard Ebooks（https://standardebooks.org/ebooks）官方书目URL，"
    "调oit_reading_acquire校验入库，不把摘要/盗版当全文；章节讨论有进展用oit_reading_memory(save/lookup)同步摘要与批注，不虚构未返回原文。"
)

_SLEEP_WORDS = ("睡", "晚安", "熬夜", "延后", "推迟", "几点睡", "困", "休息")
_TIRED_WORDS = ("累", "疲惫", "疲劳", "困", "休息", "歇会", "歇一会", "歇会儿", "暂停", "撑不住", "没精力")
_SERMON_WORDS = ("说教", "管管我", "监督", "改掉", "拖延", "习惯", "自律", "戒掉", "坚持不下来", "摆烂", "计划")
_SUBJECT_WORDS = (
    "数学题", "物理题", "化学题", "生物题", "语文题", "英语题", "解题", "答案", "试卷",
    "推导", "证明", "计算", "方程", "函数", "积分", "微分", "导数", "矩阵", "概率", "物理", "化学",
    "生物", "数学", "英语", "语法", "翻译", "错题", "公式", "定理",
)
_OFFENSE_WORDS = ("道歉", "对不起", "抱歉", "原谅", "冒犯", "生气", "错怪", "赔礼", "赔罪", "和好")
_MUSIC_WORDS = ("音乐", "弹琴", "钢琴", "演奏", "曲", "乐谱", "midi", "music", "练习", "复盘", "原曲", "小节", "练琴", "伴奏")
_NET_WORDS = ("搜", "查一下", "百度", "联网", "网上", "官网", "新闻", "最新", "乐谱", "谱子", "search")
_REL_WORDS = ("喜欢你", "爱你", "表白", "告白", "在一起", "交往", "女朋友", "男朋友", "亲密", "我们关系", "确认关系", "恋爱关系", "恋爱", "结婚", "嫁给")
_COREAD_WORDS = ("共读", "一起读", "读书", "书库", "书单", "章节", "批注", "gutenberg", "standardebooks", "小说", "文学")


def conditional_protocol_note(
    *,
    user_text: str = "",
    kind: str = "user",
    is_claudia_persona: bool = False,
    has_schedule: bool = False,
    near_sleep: bool = False,
    sleep_delay_active: bool = False,
    has_sermon_rules: bool = False,
    has_sermon_memory: bool = False,
    has_image: bool = False,
    answer_images_on: bool = False,
    active_offenses: int = 0,
    valence: float = 0.0,
    tension: float = 0.0,
    burst_active: bool = False,
    music_playing: bool = False,
    music_attached: bool = False,
    net_phase: str = "",
    related: bool = False,
    allow_relationship: bool = True,
    relationship_pending: bool = False,
    reading_mode: bool = False,
    reading_context: str = "",
    coread_asking: bool = False,
    has_irony: bool = False,
) -> str:
    """按本轮实际状态与用户输入，临时附加仅在对应场景生效的规则说明（不写入长期记录或静态 system）。"""
    low = str(user_text or "").lower()
    notes = []
    if any(word in low for word in ("图表", "画图", "绘图", "柱状图", "折线图", "表格", "关系图", "流程图", "函数图", "可视化", "测验", "3d", "chart", "plot", "diagram", "table", "quiz")):
        from visual_widgets import GUIDE
        notes.append(GUIDE)

    if has_schedule and (
        near_sleep or sleep_delay_active or music_playing or burst_active or tension >= 50
        or any(w in low for w in _SLEEP_WORDS)
    ):
        notes.append(SLEEP_DELAY_RULE)

    if has_schedule and (
        near_sleep or tension >= 50 or burst_active
        or any(w in low for w in _TIRED_WORDS)
    ):
        notes.append(TIRED_BREAK_RULE)

    if has_sermon_rules and (
        has_sermon_memory or (burst_active and valence < 0)
        or any(w in low for w in _SERMON_WORDS)
    ):
        notes.append(SERMON_RULE)

    if has_image or any(w in low for w in _SUBJECT_WORDS):
        notes.append((SUBJECT_RULE_WITH_IMAGE + ANSWER_IMAGE_RULE) if answer_images_on else SUBJECT_RULE)

    if (
        active_offenses > 0 or valence < 0
        or (kind in ("user", "retry") and tension >= 50)
        or any(w in low for w in _OFFENSE_WORDS)
    ):
        notes.append(OFFENSE_RULE + (OFFENSE_CLAUDIA_RULE if is_claudia_persona else ""))

    if music_playing or music_attached or any(w in low for w in _MUSIC_WORDS):
        notes.append(MUSIC_RULE_HEAD + (MUSIC_CLAUDIA_GATE if is_claudia_persona else "") + MUSIC_RULE_TAIL)

    if net_phase in ("wait", "on") or kind in ("net", "net_again") or any(w in low for w in _NET_WORDS):
        notes.append(NETWORK_RULE)

    if allow_relationship and not related and (
        relationship_pending
        or (kind == "proactive" and any(w in low for w in ("告白", "我们关系", "确认关系", "恋爱关系", "喜欢你", "喜欢")))
        or any(w in low for w in _REL_WORDS)
    ):
        notes.append(RELATIONSHIP_RULE)

    if reading_mode or bool(str(reading_context or "").strip()) or coread_asking or any(w in low for w in _COREAD_WORDS):
        notes.append(COREAD_RULE)

    if has_irony or "irony" in low or "反话" in low:
        notes.append(IRONY_PROMPT)

    return "\n".join(notes)


def prefix_prompt(split: bool = True) -> str:
    """两端共用的原生工具协议；Assistant 同样接收前置说明。"""
    from pathlib import Path
    protocol = (Path(__file__).resolve().parent.parent / "defaults" / "comm_protocol.txt").read_text(encoding="utf-8")
    return protocol.replace("{split_rule}", "")
