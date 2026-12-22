# -*- coding: utf-8 -*-
"""文学素养动态练习引擎：基于新版单元规约、8 种训练模式与 4 类动态任务生成细读/改写/对照/短评练习。"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from .course_ai import PERSONAL_USE_COPYRIGHT_NOTE
from .literature_stages import GENRE_MAP, genre_label, get_lit_stage_for_unit
from .practice_spec import (
    PRACTICE_MODES,
    build_practice_prompt_context,
    get_unit_practice_spec,
    normalize_practice_mode,
)

LIT_TASK_TYPES: tuple[str, ...] = (
    "close_reading",
    "paired_comparison",
    "imitation_rewrite",
    "short_critique",
)

LIT_TASK_TYPE_LABELS: dict[str, str] = {
    "close_reading": "新选段细读",
    "paired_comparison": "双选段对照",
    "imitation_rewrite": "片段仿写/改写",
    "short_critique": "开放式微短评",
}

_SOURCE_MODES = ("auto", "book", "custom_excerpt")


def _q(qid: str, prompt: str, hint: str, dim: str) -> dict[str, str]:
    """构造单道练习题字典。"""
    return {"id": qid, "prompt": prompt, "hint": hint, "dim": dim}


# 本地备用选段库：按单元家族提供未剧透、短小完整的原创练习选段（不含需核对的真实典籍直引）。
# 0.7 文言与 0.8/0.exam 跨体裁对照段在需要人工核对时标记 needs_human_review。
_LOCAL_EXCERPTS: dict[str, list[dict[str, Any]]] = {
    "0.1": [
        {
            "family": "lit.dyn.01.station-umbrella",
            "title": "末班站台的借伞",
            "genre": "fiction",
            "text": (
                "末班公交进站前，雨斜着打在候车棚的铁皮顶上，声音又密又沉。林姨把帆布袋换到左肩，"
                "先回头看了一眼身后刚跑进棚里的实习生——年轻人衬衫湿透了半边，正用手背抹掉眼镜片上的水。"
                "林姨没说话，从袋子里抽出一把折叠伞，在铁栏杆上磕掉残余的雨水，递到他面前。"
                "年轻人连忙摆手，说前面两站就能换乘地铁。林姨只把伞柄又往前送了半寸：“我下站就是小区门口，"
                "你那眼镜再淋就看不清站牌了。”车灯切开雨幕拐进站台时，她率先一步踩上踏板，回身替他挡住门边溅起的泥水，"
                "直到年轻人收起那句没说完的推辞，接过伞跟上了车。"
            ),
            "needs_human_review": False,
        },
        {
            "family": "lit.dyn.01.urban-benches",
            "title": "城市长椅为何少了扶手以外的空位",
            "genre": "nonfiction",
            "text": (
                "许多人以为，街头长椅中间多出来的那道金属横杆只是为了方便老年人起身借力。"
                "然而在不少城市的公共设施更新清单里，这类“防躺隔断”其实承担着双重功能：一方面确实提供支撑，"
                "另一方面也悄悄重新划定了谁被允许在公共空间里停留多久。问题不在于某一张椅子能否躺人，"
                "而在于城市往往用看似中性的工业设计，把原本需要协商的照护与秩序难题悄无声息地藏进钢材弧度里。"
                "换言之，想读懂一座街区真正的待客之道，不妨少看宣传册上的标语，多看它把长椅做成了什么形状。"
            ),
            "needs_human_review": False,
        },
    ],
    "0.2": [
        {
            "family": "lit.dyn.02.bakery-ledger",
            "title": "打烊前的账本",
            "genre": "fiction",
            "text": (
                "九点过十分，街角面包店的灯只剩柜台上方一盏。店长阿周把没卖完的六只全麦欧包逐个装进牛皮纸袋，"
                "没贴常见的半价标签，只在每个袋口折了两道死折，用记号笔写上当天日期。收银台旁的零钱匣已经点过，"
                "他把当天的纸币按面额捋齐，唯独留了三枚一元硬币在桌角，用玻璃镇纸压着。"
                "学徒小唐提着垃圾袋出来，看见后门留着一条掌宽的缝，刚想去顺手带死，阿周抬手制止了他："
                "“别锁，等会儿风大也吹不开。”说完，他提着那只贴着蓝胶带的保温箱走进里间，把账本翻到了空白的那一页。"
            ),
            "needs_human_review": False,
        },
        {
            "family": "lit.dyn.02.archive-report",
            "title": "社区修缮回访纪要",
            "genre": "documentary",
            "text": (
                "老楼加装电梯完工三个月后，居委会的回访表显示“多数低层住户对施工噪音表示理解”。"
                "但在附页的口头备注栏里，记录员手写了三条简短信息：二楼东户老人在施工两周内曾搬去女儿家暂住；"
                "一楼西户的阳台晾衣架在吊装当天被碰歪，至今仍待物业协调更换；三楼两户则提到早高峰等待时间比预期多出约一分钟。"
                "纪要末尾的汇总段落没有提及这些具体条目，只写明“项目整体运行平稳，后续将视情况持续跟进”。"
            ),
            "needs_human_review": False,
        },
    ],
    "0.3": [
        {
            "family": "lit.dyn.03.dinner-teapot",
            "title": "饭桌上的旧茶壶",
            "genre": "fiction",
            "text": (
                "搬家那天，母女俩忙到下午四点，纸箱已经堆满了玄关。女儿顺手拿起茶几上那把壶嘴磕掉一角的粗陶茶壶，"
                "掂了掂说：“这个也挺沉的，新家柜子小，要不别带了？”母亲正在擦窗框，背对着她没回头，"
                "过了几秒才说：“你爸当年出差背回来的，摔不坏。”“那不都用不锈钢壶了嘛。”女儿笑了一声，"
                "语气很轻，手却没往垃圾袋那边挪。母亲把抹布拧干搭在盆沿上，转过身把茶壶接过去，仔细用旧报纸包了两层，"
                "放进了装书的那个箱子最上头。“我搁这儿，又不占你厨房地方。”她说完便去收拾鞋架，"
                "女儿站了一会儿，默默把原本放在旁边的两个玻璃杯也抽出一张报纸包了起来。"
            ),
            "needs_human_review": False,
        },
        {
            "family": "lit.dyn.03.train-platform",
            "title": "候车室的两次报站",
            "genre": "fiction",
            "text": (
                "广播第一遍播报检票时，老陈把折叠棋盘合上，却没有站起来。坐在对面的表弟看了眼表，"
                "说：“再不走要排长队了。”老陈盯着棋盘边角掉漆的地方，嗯了一声：“这局还没下完呢，你让了我一车。”"
                "表弟把已经拉到一半的拉杆箱拉链又拉回去，低声说：“不急，上回你输我两局，这回算是扯平。”"
                "第二遍广播响起，两人还是没动，直到检票口亮起绿灯，老陈才忽然笑着拍了下膝盖：“行了，"
                "车不等人，下回过年接着下。”站起身时，他把那枚红车单独放进了自己外套口袋里。"
            ),
            "needs_human_review": False,
        },
    ],
    "0.4": [
        {
            "family": "lit.dyn.04.night-repair",
            "title": "修鞋铺的最后一盏灯",
            "genre": "documentary",
            "text": (
                "巷子拆迁通告贴出后，修鞋铺的蓝布帘子反而挂得比平日更晚。老宋把工具按大小摆在油亮的木案上，"
                "每修完一双，就在鞋底边缘多抹一圈黑蜡，拿旧棉布擦到泛起哑光才递给客人。"
                "有熟客劝他省点力气，早些把摊子收了去帮儿子带孙子。老宋低着头剪线头，过了半天才答："
                "“这一片老街坊的脚型我记得熟，新商场那头机器压出来的底子硬，踩两年还得找地方补。”"
                "说完他又补了一句：“再多撑个把月，等你们把冬靴都检修完。”说话时，他把那把磨短半截的锥子又在磨石上蹭了两下。"
            ),
            "needs_human_review": False,
        },
        {
            "family": "lit.dyn.04.library-return",
            "title": "归还箱里的便签",
            "genre": "essay",
            "text": (
                "在旧书流通站做志愿者半年后，我最期待的不是新捐赠的精装画册，而是夹在平装书里的只言片语。"
                "有人在《气象学简史》的末页写着“台风夜读完，窗外风声像书里的示意图”；也有人在菜谱旁边用铅笔标了"
                "“少放半勺盐，家里老人不爱咸”。这些痕迹谈不上高深，却让本来冷冰冰的借阅编号多出了一层体温。"
                "书本身或许不会记得谁曾翻过它，但被铅笔折过角的那一页，替陌生人之间保留了一瞬极安静的照面。"
            ),
            "needs_human_review": False,
        },
    ],
    "0.5": [
        {
            "family": "lit.dyn.05.witness-corridor",
            "title": "走廊里的误判",
            "genre": "fiction",
            "text": (
                "我刚走出楼梯口，就看见新搬来的邻居慌张地把一串钥匙塞进外套口袋，随即快步冲下了楼。"
                "门缝里还飘着一点焦糊味。我心里立刻一沉——他八成是忘了关火，怕担责任才急着躲出去。"
                "我赶紧敲响对面门，没人应，便去楼下物业报了警。二十分钟后，邻居拎着两袋刚买的鲜奶和小苏打气喘吁吁跑回来，"
                "脸上全是汗。听完物业的话，他先愣住，随即无奈地拉开自家门：灶台早就关着，焦味其实是楼下烤焦了花生。"
                "“我刚才急着出门，是发现水电卡没钱，怕断电把冰箱里的药化了。”我站在门口，忽然不知道手里那张报修回执该往哪儿放。"
            ),
            "needs_human_review": False,
        },
        {
            "family": "lit.dyn.05.meeting-minutes",
            "title": "两份同场记录",
            "genre": "nonfiction",
            "text": (
                "部门周会结束后，两位参会者各自写了一段纪要。实习生林澈写道：“主管在讨论新方案时两次打断王姐，"
                "语气明显不耐烦，会议气氛因此骤降，最后无人再敢提反对意见。”而项目经理陈默的备忘录则记着："
                "“时间仅剩十二分钟，王姐所举个案已在去年复盘中讨论过，遂请其会后单独发邮件补充，以便尽快敲定下周排期。”"
                "同一场十二分钟的对话，只因两位记录者掌握的前情与压力不同，在纸面上长出了截然相反的因果链。"
            ),
            "needs_human_review": False,
        },
    ],
    "0.6": [
        {
            "family": "lit.dyn.06.slow-note-taking",
            "title": "慢一点的笔记才记得住吗",
            "genre": "nonfiction",
            "text": (
                "不少人迷信高速摘抄工具，认为只要把讲座或长文一键转成要点清单，知识就自动装进了脑子。"
                "其实，在大多数需要迁移理解的领域里，适度放慢记录速度——用自己的短句重述，并标注一处拿不准的疑问——"
                "往往比逐字抄录更有助于建立记忆联结。当然，这并非全盘否定电子整理：当任务只是核对日期、书目或实验参数时，"
                "精确摘录反而更省力可靠。真正让人停滞在“假性掌握”里的，从来不是工具本身，而是误把“保存下来”等同于“已经想通”。"
            ),
            "needs_human_review": False,
        },
        {
            "family": "lit.dyn.06.public-reading-room",
            "title": "延长开放时间够不够",
            "genre": "nonfiction",
            "text": (
                "讨论社区书房该如何留住年轻人时，最常见的方案是把闭馆时间从晚九点延到十一点。"
                "延时的确能照顾一部分加班通勤者，但如果书房依然只有整齐划一的长桌、禁止低声交流且缺少能借回家的近期读物，"
                "单纯拉长亮灯时间，往往只能让本来就会来的人多坐两小时。空间能不能长出持续的阅读习惯，"
                "关键在于它是否回应了“读完之后想换个角度聊聊或带走”的实际需求——当然，在预算极紧的街区，先守住基本开放时段仍是前提。"
            ),
            "needs_human_review": False,
        },
    ],
    "0.7": [
        {
            "family": "lit.dyn.07.rain-pavilion",
            "title": "雨中过亭小记（拟古练读）",
            "genre": "classic",
            "text": (
                "暮雨骤至，遂入山亭暂避。亭甚隘，仅容三五人。初闻瓦声嘈杂，似千骑并驰；久之，风歇雨细，"
                "檐溜滴阶，乃可一一数之。旁有樵者，卸担而坐，出冷饼食之，意颇自适。余问：“山路滑，何不早归？”"
                "樵者笑曰：“雨无常期，行亦可，坐亦可，但得须臾安耳。”余默然，视亭外远峰隐入云气，不复辨其棱角。"
                "既而云隙微明，樵者负薪先去，余乃理衣徐行，不复惜湿。\n"
                "【词注参考】隘：狭窄；久之：过了很久；檐溜：屋檐滴水；但得：只要得到；须臾：片刻；徐行：慢慢走。"
            ),
            "needs_human_review": True,
        },
        {
            "family": "lit.dyn.07.lantern-courtyard",
            "title": "夜窗灯影（拟古练读）",
            "genre": "classic",
            "text": (
                "冬夜风清，庭竹摇影于纸窗，疏密无定。余独坐案头，摊旧卷欲读，然倦意渐生，终不忍掩卷。"
                "忽闻叩门声，启视之，乃邻翁持灯立阶下，手提瓦壶一具，曰：“寒甚，偶温姜汤，独饮无味，可分一瓯乎？”"
                "余欣然延入，相对啜饮。翁不善多言，惟问今年米价几何，又笑指窗上竹影曰：“风停则画亦停矣。”"
                "及归，灯晕渐远，余返座视卷，虽仍未卒读，而心已暖然。\n"
                "【词注参考】疏密：稀疏与密集；瓯：小碗/杯；延入：请进屋；卒读：读完；暖然：温暖的样子。"
            ),
            "needs_human_review": True,
        },
    ],
    "0.8": [
        {
            "family": "lit.dyn.08.paired-dusk",
            "title": "母题：城市黄昏的停顿",
            "genre": "essay",
            "text": (
                "【文本甲 · 叙事随笔】晚六点半的菜市场开始落闸。卖豆腐的摊主把最后一盆清水泼在水泥地上，"
                "白雾顺着排水沟滚出半米远，很快被过路电动车的轮胎碾散。收摊的人并不急着告别，只是互相问一句"
                "“明天青菜还进不进”，声音压在拉闸门哗啦啦的铁声底下，听不清尾音。"
            ),
            "contrast_text": (
                "【文本乙 · 非虚构观察】城市社会学中常把“过渡时段”视作社区关系重新显影的窗口：当白昼的交易规则退场、"
                "夜间的私人封闭尚未完全合拢时，邻里往往借助重复出现的微小寒暄维持低成本的信任网络。"
                "不过，这种松弛并非天然稳固；一旦街区改为完全依赖即时配送与封闭物业，类似的非正式停顿也会随之萎缩。"
            ),
            "needs_human_review": False,
        },
    ],
    "0.exam": [
        {
            "family": "lit.dyn.exam.bridge-and-rule",
            "title": "综合检阅：旧渡桥与改线通告",
            "genre": "fiction",
            "text": (
                "【文本甲 · 叙事】镇北那座木桥栏杆早松了，可修桥的木料运进村口三天，老匠人却一直没动刨子。"
                "年轻干部来催，老匠人蹲在桥头摸着被雨水泡发胀的榫眼，只说：“得等风把湿气再逼出一层。”"
                "年轻人急得直看手机里的工期表，嘟囔一句“现在谁还等风呢”，转身去给上级打电话。"
                "木桥边上，两个背书包的孩子照旧踮着脚走过那块发晃的桥板，回头冲老匠人挥手。\n"
            ),
            "contrast_text": (
                "【文本乙 · 非虚构】地方工程的进度矛盾，常常不只是“守旧”与“高效”的简单对立。"
                "工期表强调可量化、可追责的时间节点，而经验性工艺关注的是材料在特定气候下的耐久边界。"
                "如果双方只在各自的话语里互相指责，短期内即便按时合拢，也可能把隐患推迟给下一个雨季。"
            ),
            "needs_human_review": False,
        },
    ],
}

# Stage 1–4 通用回退选段（原创现代短段）
_STAGE_FALLBACK_EXCERPTS: dict[int, dict[str, Any]] = {
    1: {
        "family": "lit.dyn.s1.old-receipt",
        "title": "抽屉底的旧收据",
        "genre": "fiction",
        "text": (
            "整理书桌时，他在最底层抽屉里摸出一张发脆的修理单。日期是七年前的冬月，维修项目写着“旧自行车换链条”，"
            "金额只有十二元，右下角却被人用蓝圆珠笔端端正正地画了一颗五角星。他把纸片对着窗光看了两秒，"
            "没有扔进废纸篓，而是顺手夹进了正在读的那本旧字典的扉页里。桌上的闹钟滴答走过整点，窗外有人骑车摁了两声脆铃。"
        ),
        "needs_human_review": False,
    },
    2: {
        "family": "lit.dyn.s2.window-shift",
        "title": "三年与三秒",
        "genre": "fiction",
        "text": (
            "之后三年里，巷口拆了两排平房，新修了地铁围挡，连卖早点的夫妻都换成了外地口音。"
            "直到那个闷热的傍晚，台风预报刚刚改成黄色，楼下铁门忽然响了两下缓慢的叩击。他放下手里的水杯，"
            "听见自己拖鞋踩在木地板上的轻响，一步，两步，在门把手上停了一瞬，才慢慢拧开。"
        ),
        "needs_human_review": False,
    },
    3: {
        "family": "lit.dyn.s3.notice-footnote",
        "title": "公告与小字备注",
        "genre": "nonfiction",
        "text": (
            "街区改造通告的正文第一行用加粗黑体写着：“本次亮化与外立面翻新方案获居民广泛支持，施工周期将严格压缩。”"
            "翻到背面最底端，才有一行略小的灰色注释：“沿街一楼六户商户因夜间营业噪声问题，尚待另行协商补偿与临时经营点。”"
            "两段文字同印在一张纸上，却分别服务于“呈现共识”与“保留程序免责”两种不同的写作目标。"
        ),
        "needs_human_review": False,
    },
    4: {
        "family": "lit.dyn.s4.city-index",
        "title": "地图之外的旧门牌",
        "genre": "essay",
        "text": (
            "手机导航总能在一秒钟内算出最快路线，却不会标出哪家旧五金店会在雨天借人一把长柄伞，"
            "也不会提醒哪条巷子转角的老槐树下常年摆着一只空马扎。城市在精度更高的坐标系里不断刷新，"
            "而真正让记忆滞留的，恰恰是这些无法被压缩成最短路径的冗余细节——当然，若一味沉溺怀旧而忽略老旧管网与无障碍困境，"
            "这种抒情也就变成了轻飘飘的旁观。"
        ),
        "needs_human_review": False,
    },
}


def _choose_task_type(unit_id: str, practice_mode: str, requested: str | None) -> str:
    """按请求或 (unit_id, practice_mode) 智能决定任务类型。"""
    req = str(requested or "auto").strip().lower()
    if req in LIT_TASK_TYPES:
        return req
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)
    if pm == "mixed" or uid == "0.exam":
        return "paired_comparison"
    if uid in ("0.8", "3.3", "4.3"):
        return "paired_comparison" if pm in ("similar", "variant", "delayed_novel", "revisit", "redo") else "short_critique"
    if pm == "stretch":
        return "imitation_rewrite" if uid in ("0.1", "0.2", "0.3", "0.5", "0.7", "2.1") else "short_critique"
    if uid in ("0.4", "1.4", "2.4", "3.4", "4.4") and pm in ("variant", "delayed_novel"):
        return "short_critique"
    return "close_reading"


def _resolve_source(
    unit_id: str,
    book: dict[str, Any] | None,
    custom_excerpt: str,
    avoid_families: list[str] | None,
    task_type: str,
) -> dict[str, Any]:
    """决定本次练习选段来源：用户自定义粘贴 > 书架自选书目 > 本地原创选段库。"""
    custom = str(custom_excerpt or "").strip()
    avoid_set = {str(x).strip() for x in (avoid_families or []) if str(x).strip()}
    uid = str(unit_id or "0.1").strip()

    if custom:
        title = str((book or {}).get("title") or "自定义粘贴选段").strip()
        genre = str((book or {}).get("genre") or "free").strip()
        if genre not in GENRE_MAP:
            genre = "free"
        return {
            "source_mode": "custom_excerpt",
            "source": "custom",
            "source_label": f"自定义选段 · {title}",
            "material_family": f"lit.custom.{uid}",
            "genre": genre,
            "generated_excerpt": custom,
            "contrast_excerpt": "",
            "needs_human_review": uid == "0.7",
        }

    # 从本地选段库挑一条尽量未用过的材料
    pool = list(_LOCAL_EXCERPTS.get(uid) or [])
    if not pool:
        st = get_lit_stage_for_unit(uid)
        pool = [_STAGE_FALLBACK_EXCERPTS.get(st, _STAGE_FALLBACK_EXCERPTS[1])]

    chosen = pool[0]
    for cand in pool:
        fam = str(cand.get("family") or "")
        tit = str(cand.get("title") or "")
        if fam not in avoid_set and tit not in avoid_set:
            chosen = cand
            break

    contrast_excerpt = str(chosen.get("contrast_text") or "").strip()
    if task_type == "paired_comparison" and not contrast_excerpt:
        # 从相邻选段补充一条作为对照文本，确保双选段对照任务可用
        alt_pool = [c for c in pool if c is not chosen]
        if alt_pool:
            contrast_excerpt = str(alt_pool[0].get("text") or "").strip()
        else:
            fallback_b = _LOCAL_EXCERPTS.get("0.6", [{}])[0]
            contrast_excerpt = str(fallback_b.get("text") or "").strip()

    if isinstance(book, dict) and str(book.get("title") or "").strip():
        b_title = str(book.get("title")).strip()
        b_genre = str(book.get("genre") or chosen.get("genre") or "free").strip()
        if b_genre not in GENRE_MAP:
            b_genre = "free"
        return {
            "source_mode": "book",
            "source": "local",
            "source_label": f"书架联动 · 《{b_title}》（{genre_label(b_genre)} · 离线对照段）",
            "material_family": str(chosen.get("family") or f"lit.dyn.{uid}"),
            "genre": b_genre,
            "generated_excerpt": str(chosen.get("text") or ""),
            "contrast_excerpt": contrast_excerpt,
            "needs_human_review": bool(chosen.get("needs_human_review", False)),
        }

    return {
        "source_mode": "auto",
        "source": "local",
        "source_label": f"本地新选段 · {chosen.get('title') or uid}",
        "material_family": str(chosen.get("family") or f"lit.dyn.{uid}"),
        "genre": str(chosen.get("genre") or "free"),
        "generated_excerpt": str(chosen.get("text") or ""),
        "contrast_excerpt": contrast_excerpt,
        "needs_human_review": bool(chosen.get("needs_human_review", False)),
    }


def _build_default_rubric(unit_id: str, task_type: str, spec: dict[str, Any]) -> dict[str, str]:
    """生成三档评分标准（fail / pass / excellent）。"""
    base = spec.get("rubric_summary") or {}
    if task_type == "paired_comparison":
        return {
            "fail": "只各自复述两段内容，缺少共同对比轴或没有原文引号锚点。",
            "pass": "能立住一条共同比较轴，甲乙两段各至少引用 1 处原句并指出写法差异。",
            "excellent": "不仅对比视角/句法/证据分工，还说明各自边界与未言明的留白处。",
        }
    if task_type == "imitation_rewrite":
        return {
            "fail": "只是同义替换或扩写抒情形容词，未按要求完成视角或留白策略转换。",
            "pass": "准确执行改写约束（如切换叙述视角或去直白抒情），并简要说明改动效果。",
            "excellent": "改写自然克制、细节可感，能清楚点出原稿与改写稿在信息权限或情绪张力上的得失。",
        }
    if task_type == "short_critique":
        return {
            "fail": "通篇空泛赞叹或情绪化表态，缺少原文原句支撑与逻辑层次。",
            "pass": "包含核心判断 + 至少 1 处精确原文引证 + 对写法或立场的具体分析。",
            "excellent": "结构紧凑有推进，既点透关键机制，也能守住样本边界并提出有分寸的追问。",
        }
    if str(unit_id) == "0.3":
        return {
            "fail": "退化为“没明说所以不知道”的干瘪免责，或无依据武断定论，未做双解比较。",
            "pass": "能找出制造留白的具体线索，给出两种合理读法并比较哪一种证据更强。",
            "excellent": "多处细节交汇立据，精准区分强/中支撑读法，并排除与原文冲突的解读。",
        }
    if all(str(base.get(k) or "").strip() for k in ("fail", "pass", "excellent")):
        return {k: str(base[k]).strip() for k in ("fail", "pass", "excellent")}
    return {
        "fail": "脱离原文空谈或脑补越界，未给出可核验的原句依据。",
        "pass": "忠实贴合文本主干，至少锚定 1 处原句并完成本单元核心分析动作。",
        "excellent": "证据链严密、能拆解写法与边界，并表达克制而独立的判断。",
    }


def _build_questions(unit_id: str, task_type: str, practice_mode: str, spec: dict[str, Any]) -> list[dict[str, str]]:
    """按单元编号与任务类型构建精确对齐教学规约的练习题列表。"""
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)

    if task_type == "paired_comparison":
        return [
            _q("q1", "请用一句话立住甲、乙两段共同面对的核心母题或对比轴（例如视角距离、信息呈现方式或证据类型）。", "避免写成两篇互不相关的读后感。", "comprehension"),
            _q("q2", "请分别从甲段与乙段各精确摘引至少 1 处短句，对比两者在表达策略或论证分工上的核心差异。", "引号内保留原字，紧扣差异点分析。", "evidence"),
            _q("q3", "这两段各自的写法优势和盲区是什么？有没有它们都没写明、必须留白的问题？", "收住样本边界，不作一刀切总结。", "reflection"),
        ]
    if task_type == "imitation_rewrite":
        if uid in ("0.5", "2.1"):
            rewrite_task = "请将选段中约 80–140 字改写为另一人物或旁观者的有限视角，刻意保留一处原本看不见的动机盲区。"
        elif uid == "0.7":
            rewrite_task = "请保留选段核心意境，将其中两句改写为现代白话克制散文，注意不要把原本的留白直接说满。"
        else:
            rewrite_task = "请对选段做一次克制改写（80–140 字）：去掉直白的情绪或评价词，改用具体动作、物件或停顿承载张力。"
        return [
            _q("q1", "动笔前先标出原段最关键的 1 处写法锚点（视角权限、动作细节或限定语气），说明你打算改动它什么。", "明确改动目标与约束。", "craft"),
            _q("q2", rewrite_task, "不要只做近义词替换，要落实到镜头与信息控制。", "reflection"),
            _q("q3", "对比原段与你的改写稿：这次改动让你多看见了什么，又损失了什么？", "用具体词句对照说明得失。", "evidence"),
        ]
    if task_type == "short_critique":
        return [
            _q("q1", "用一句话亮明你对这段文本的核心判断（避免空泛“写得很好/很感人”）。", "先立一个可检验的靶心。", "comprehension"),
            _q("q2", "摘出至少 2 处精确原文词句，拆解作者如何靠写法、结构或限定词撑起你的判断。", "保持原字引号并紧跟词句分析。", "evidence"),
            _q("q3", "指出这段文本的一个局限、盲区或值得继续追问的问题，并守住节选的证据边界。", "公允批评优于情绪化赞贬。", "reflection"),
        ]

    # close_reading：默认 3 题，精准对齐新版 0.1..0.8 / 0.exam 核心考点
    by_unit: dict[str, list[dict[str, str]]] = {
        "0.1": [
            _q("q1", "用 2–3 句话忠实压缩这段文本的事件或论述主干，剔除形容词评价与个人脑补。", "叙事抓行动链，论述抓判断与推进。", "comprehension"),
            _q("q2", "这段文字（或其中最关键的一处细节）承担了什么段落功能？请引用 1 处原句说明。", "如推进事件、调节节奏、设限让步等。", "craft"),
            _q("q3", "如果把你摘引的那一句删掉，全段主干或氛围会缺失什么关键支撑？", "用删减对照检验抓准度。", "evidence"),
        ],
        "0.2": [
            _q("q1", "请分别列出 2 条「原文白纸黑字事实」与 2 条「有线索支撑的合理推断」（推断句须带限定词）。", "事实可核对原字，推断需标注线索。", "comprehension"),
            _q("q2", "写出 1 句读者最容易掉进去的「过度脑补」，并指出它越过了哪条原文边界。", "警惕“一定/早就/本质上”等绝对词。", "reflection"),
            _q("q3", "引用 1 处最关键的动作、数据或备注原句，说明它把证据边界卡在了哪里。", "逐字引号锚定。", "evidence"),
        ],
        "0.3": [
            _q("q1", "找出这段文本里制造「留白、停顿或言外之意」的最关键线索（动作、神态、对话反差等），并逐字引用。", "不要写“没明说所以不知道”。", "evidence"),
            _q("q2", "围绕这处留白提出两种合理读法，并做双解比较证据强度：哪一种在原文中支撑更强、哪一种支撑较弱？为什么？", "至少对照两处线索比较证据交汇程度，排除与原文冲突的读法。", "reflection"),
            _q("q3", "如果强行把这处潜台词改写成唯一直白的内心独白，会破坏原文的什么张力？", "体会克制与复义的价值。", "craft"),
        ],
        "0.4": [
            _q("q1", "围绕这段文本写一组「判断—引文—分析」三连击，引号内务必逐字对应原文。", "引文优先选 6–18 字精准短句。", "evidence"),
            _q("q2", "你引用的那句话里，哪一个动词、语气词或意象最撑得住你的判断？", "拆解词句本身而非贴完引号就停。", "craft"),
            _q("q3", "你的这一判断「不能证明到哪一步」？请用一句话标出证据范围边界。", "避免过度外推。", "reflection"),
        ],
        "0.5": [
            _q("q1", "按时间顺序列出这段文本的客观行动链，检查其中哪一步存在「先后不等于因果」的风险。", "先把时间线排干净再谈因果。", "comprehension"),
            _q("q2", "这段叙述视角（POV）能直接看见什么，又刻意屏蔽了什么盲区？引用 1 处标志性词句说明。", "留意“我以为”“语气明显”等主观标记。", "craft"),
            _q("q3", "若把视角盲区里被忽略的那一方换到台前，哪些原本看似确定的结论会动摇？", "基于文本线索作合理推演。", "reflection"),
        ],
        "0.6": [
            _q("q1", "请按简化版 Toulmin 四要素拆解本段：主张（Claim）与论据（Grounds）分别是什么？", "分清作者结论与所举例子。", "comprehension"),
            _q("q2", "从论据跨向主张之间，作者默认了哪条没有明说的隐含前提（Warrant）？", "补出搭桥的那条底层预设。", "reflection"),
            _q("q3", "摘出原文中的至少 1 处限定词或让步条件（Qualifier），说明若删去它会怎样歪曲论证诚实度。", "如“往往”“大多数”“当然/只限”。", "evidence"),
        ],
        "0.7": [
            _q("q1", "借助词注疏通这段浅近文言，补齐两处被省略的主语，并精准解释 2 个关键实词或虚词的语境义。", "切勿直接用现代双音词望文生义。", "comprehension"),
            _q("q2", "摘出 1 处最凝练的原句（如景物白描或收束叹词），分析它比直白翻译多藏了什么留白与余韵。", "留意“乃/但/耳/惟”等停顿收束字。", "craft"),
            _q("q3", "若需向初学者核对这几句翻译与典故，你会重点标出哪一处最易误译或存疑的字句？", "保持词义核验意识。", "evidence"),
        ],
        "0.8": [
            _q("q1", "概括本段围绕母题采取的核心表达策略，并指出它在视角距离或句法节奏上的特征。", "立足细节不空谈体裁标签。", "craft"),
            _q("q2", "引用 1 处原文关键句，说明若换成另一体裁（如纪实/非虚构/小说）写同题，最先要改动什么？", "建立跨体裁参照意识。", "evidence"),
            _q("q3", "收束本段能证实的结论边界，指出还有哪一处问题需要读到更大语境才能判断。", "克制收尾。", "reflection"),
        ],
    }
    qs = copy.deepcopy(by_unit.get(uid))
    if not qs:
        qs = [
            _q("q1", f"紧扣「{spec.get('title') or uid}」目标，忠实概括这段文本的核心主干与段落推进。", "不脑补原文未交代的内容。", "comprehension"),
            _q("q2", "摘出至少 1 处最关键的原文词句，拆解作者如何靠具体写法支撑这一效果。", "逐字引号锚定。", "evidence"),
            _q("q3", "写下一处你的独立判断或保留追问，并说明证据边界到哪里为止。", "避免空泛赞叹。", "reflection"),
        ]
    if pm == "targeted_weak":
        qs[-1]["hint"] = f"{qs[-1]['hint']}（本轮定向补弱，请务必在作答里正面回应历史薄弱点。）"
    return qs


def _build_scaffold(spec: dict[str, Any], genre: str, task_type: str) -> list[str]:
    """构建贴合单元目标与任务类型的写作/细读脚手架。"""
    base = [
        f"任务类型：{LIT_TASK_TYPE_LABELS.get(task_type, task_type)}",
        f"当前体裁镜头：{genre_label(genre)} — {(GENRE_MAP.get(genre) or GENRE_MAP['free'])['focus_hint']}",
    ]
    concepts = spec.get("concept_titles") or []
    if concepts:
        base.append(f"单元核心要点：{' / '.join(concepts[:3])}")
    if task_type == "paired_comparison":
        base.append("结构建议：立共同比较轴 → 甲段短引与分析 → 乙段短引与对照 → 收束差异与边界。")
    elif task_type == "imitation_rewrite":
        base.append("改写自检：确认删去了直白抒情/越权心理，改由可见细节、停顿或视角限制承重。")
    elif task_type == "short_critique":
        base.append("短评骨架：核心判断 → 原文精确短引 → 写法/逻辑拆解 → 边界声明或保留追问。")
    else:
        base.append("细读顺序：先贴原文抓主干/线索，再用引号原字立据，最后才做克制推断与边界收束。")
    return base


def _build_review_prompt(unit_id: str, task_type: str) -> str:
    """返回对应的微短评/写作要求提示。"""
    if task_type == "paired_comparison":
        return "写一篇 180–260 字的跨文本/双段对照短评：先立共同比较轴，甲乙各引 1 处原句，最后收束边界。"
    if task_type == "imitation_rewrite":
        return "先贴出你的 80–140 字改写稿，再用 60–100 字对照说明改动得失与视角/留白变化。"
    if task_type == "short_critique":
        return "写一篇 160–240 字的开放式微短评：包含明确主张、至少 2 处原文短引、写法拆解与一处保留追问。"
    if str(unit_id) == "0.3":
        return "写一段 120–180 字的留白分析：锚定 1–2 处原文线索，比较两种合理读法的证据强弱。"
    if str(unit_id) == "0.7":
        return "写一段 120–180 字的文言小品札记：先落实关键实虚词字义，再品读留白与收束语气。"
    return "写一段 100–180 字的细读微短评：包含「判断 + 精确原文引证 + 写法或边界分析」。"


def _compute_needs_human_review(unit_id: str, excerpt: str, source_flag: bool) -> bool:
    """判断是否需要人工复核标记（文言字词/译写或直引出处）。"""
    uid = str(unit_id or "")
    text = str(excerpt or "")
    if source_flag or uid == "0.7":
        return True
    if any(mark in text for mark in ("【词注", "译写", "据《", "引自")):
        return True
    return False


def generate_literature_practice_local(
    unit_id: str,
    *,
    practice_mode: str = "similar",
    task_type: str = "auto",
    book: dict[str, Any] | None = None,
    custom_excerpt: str = "",
    weak_tags: list[str] | None = None,
    avoid_families: list[str] | None = None,
    mode: str = "lesson",
) -> dict[str, Any]:
    """本地确定性生成一次文学动态练习会话（离线/无 AI 配置或降级回退使用）。"""
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)
    spec = get_unit_practice_spec("literature", uid)
    chosen_type = _choose_task_type(uid, pm, task_type)
    src = _resolve_source(uid, book, custom_excerpt, avoid_families, chosen_type)

    questions = _build_questions(uid, chosen_type, pm, spec)
    rubric_levels = _build_default_rubric(uid, chosen_type, spec)
    weak_list = [str(w).strip() for w in (weak_tags or []) if str(w).strip()][:5]
    pm_label = PRACTICE_MODES[pm]["label"]
    needs_review = _compute_needs_human_review(uid, src["generated_excerpt"], src["needs_human_review"])

    return {
        "course": "literature",
        "unit_id": uid,
        "origin_unit": uid,
        "mode": "exam" if (mode == "exam" or uid.endswith(".exam")) else "lesson",
        "practice_mode": pm,
        "practice_mode_label": pm_label,
        "task_type": chosen_type,
        "task_type_label": LIT_TASK_TYPE_LABELS.get(chosen_type, chosen_type),
        "source": src["source"],
        "source_mode": src["source_mode"],
        "source_label": src["source_label"],
        "title": f"{spec.get('title') or uid} · {LIT_TASK_TYPE_LABELS.get(chosen_type, chosen_type)}",
        "objective": str(spec.get("objective") or ""),
        "skill_ids": list(spec.get("skill_ids") or []),
        "genre": src["genre"],
        "material_family": src["material_family"],
        "generated_excerpt": src["generated_excerpt"],
        "contrast_excerpt": src["contrast_excerpt"],
        "questions": questions,
        "rubric_levels": rubric_levels,
        "needs_human_review": needs_review,
        "scaffold": _build_scaffold(spec, src["genre"], chosen_type),
        "review_prompt": _build_review_prompt(uid, chosen_type),
        "weak_reminders": weak_list,
        "tier_tags": copy.deepcopy(spec.get("tier_tags") or {}),
        "study_minutes": int(spec.get("study_minutes") or 35),
        "practice_minutes": int(spec.get("practice_minutes") or 60),
    }


def _extract_json_obj(raw: Any) -> dict[str, Any] | None:
    """从模型返回文本中容错提取 JSON 对象。"""
    if isinstance(raw, tuple):
        raw = raw[0] if raw else ""
    text = str(raw or "").strip()
    if not text:
        return None
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _call_chat(chat_fn, profile: dict[str, Any], system: str, user_prompt: str) -> str:
    """兼容 ai_assist.chat_messages 与自定义测试桩。"""
    messages = [{"role": "user", "content": user_prompt}]
    res = chat_fn(
        profile,
        system,
        messages,
        max_tokens=1600,
        temperature=0.65,
        timeout=60.0,
    )
    if isinstance(res, tuple):
        return str(res[0] or "")
    return str(res or "")


def _build_ai_prompts(
    spec: dict[str, Any],
    practice_mode: str,
    task_type: str,
    *,
    book: dict[str, Any] | None,
    custom_excerpt: str,
    weak_tags: list[str] | None,
    avoid_families: list[str] | None,
) -> tuple[str, str]:
    """基于 build_practice_prompt_context 组装 AI 出题系统提示词与用户提示词。"""
    prereq_titles: list[str] = []
    for p_id in (spec.get("prerequisites") or [])[-3:]:
        p_spec = get_unit_practice_spec("literature", p_id)
        prereq_titles.append(f"{p_id} {p_spec.get('title') or ''}".strip())

    ctx = build_practice_prompt_context(
        spec,
        practice_mode,
        weak_tags=weak_tags,
        avoid_families=avoid_families,
        prereq_titles=prereq_titles,
    )
    uid = str(spec.get("unit_id") or "0.1")
    extra_rules: list[str] = [
        f"任务类型：{task_type}（{LIT_TASK_TYPE_LABELS.get(task_type, task_type)}）",
        "选段字数控制在 220–420 字之间，自足完整且无多余剧透；不要输出参考答案或题解。",
    ]
    if task_type == "paired_comparison":
        extra_rules.append("必须同时提供 generated_excerpt（文本甲）与 contrast_excerpt（文本乙），两者围绕同一母题形成体裁或视角对照。")
    if uid == "0.3":
        extra_rules.append("本单元为潜台词与留白：questions 中必须包含一道明确要求「提出两种合理读法并比较证据强度」的题目。")
    if uid == "0.7":
        extra_rules.append("本单元为浅近文言入门：选段需附简明词注，并将 needs_human_review 设为 true。")
    if custom_excerpt.strip():
        extra_rules.append("用户已提供自定义选段：请原样保留该选段于 generated_excerpt，仅围绕它生成针对性题目、脚手架与评分档位。")
    elif isinstance(book, dict) and str(book.get("title") or "").strip():
        extra_rules.append(
            f"书架方向参考：《{book.get('title')}》（{genre_label(str(book.get('genre') or 'free'))}）。请优先贴合该体裁氛围，生成全新原创短段。"
        )

    system = (
        "你是独立的文学素养课程出题引擎（无聊天人设）。"
        f"{PERSONAL_USE_COPYRIGHT_NOTE}"
        "严禁在输出中夹带任何聊天寒暄、标准答案或多余解释。"
        "若使用文言、直引或 AI 译写内容，务必把 needs_human_review 设为 true。"
        "只输出严格 JSON 对象，字段如下："
        '{"title":"练习标题","source_label":"素材标签","material_family":"lit.ai.唯一短标识",'
        '"genre":"fiction|essay|nonfiction|documentary|classic|free",'
        '"generated_excerpt":"220-420字选段正文","contrast_excerpt":"双选段对照时填写，否则空字符串",'
        '"questions":[{"id":"q1","prompt":"题干","hint":"提示","dim":"comprehension|evidence|craft|reflection"}],'
        '"rubric_levels":{"fail":"未达标标准","pass":"合格标准","excellent":"优秀标准"},'
        '"scaffold":["脚手架步骤1","脚手架步骤2"],'
        '"review_prompt":"微短评或改写要求",'
        '"needs_human_review":false}。'
    )
    user_parts = [ctx, "", "【本次生成约束】", *extra_rules]
    if custom_excerpt.strip():
        user_parts.extend(["", "【用户自定义选段（待出题素材）】", custom_excerpt.strip()[:2500]])
    user_parts.extend(["", "请只输出严格 JSON。"])
    return system, "\n".join(user_parts)


def generate_literature_practice_with_ai(
    profile: dict[str, Any] | None,
    unit_id: str,
    *,
    practice_mode: str = "similar",
    task_type: str = "auto",
    book: dict[str, Any] | None = None,
    custom_excerpt: str = "",
    weak_tags: list[str] | None = None,
    avoid_families: list[str] | None = None,
    mode: str = "lesson",
    chat_fn=None,
) -> dict[str, Any]:
    """优先调用 AI 按统一单元规约生成文学动态练习；不可用或失败时优雅降级本地引擎。"""
    uid = str(unit_id or "0.1").strip()
    pm = normalize_practice_mode(practice_mode)
    chosen_type = _choose_task_type(uid, pm, task_type)
    local_kwargs = dict(
        practice_mode=pm,
        task_type=chosen_type,
        book=book,
        custom_excerpt=custom_excerpt,
        weak_tags=weak_tags,
        avoid_families=avoid_families,
        mode=mode,
    )

    if not profile and chat_fn is None:
        res = generate_literature_practice_local(uid, **local_kwargs)
        res["fallback_note"] = "未配置可用 AI 模型，已自动切换为本地练习引擎。"
        return res

    spec = get_unit_practice_spec("literature", uid)
    system, user_prompt = _build_ai_prompts(
        spec,
        pm,
        chosen_type,
        book=book,
        custom_excerpt=custom_excerpt,
        weak_tags=weak_tags,
        avoid_families=avoid_families,
    )

    try:
        if chat_fn is None:
            import ai_assist
            chat_fn = ai_assist.chat_messages
        raw = _call_chat(chat_fn, profile or {}, system, user_prompt)
        obj = _extract_json_obj(raw)
        if not obj:
            raise ValueError("invalid json object")

        custom_clean = str(custom_excerpt or "").strip()
        excerpt = custom_clean or str(obj.get("generated_excerpt") or "").strip()
        if len(excerpt) < 60:
            raise ValueError("excerpt too short")

        contrast = str(obj.get("contrast_excerpt") or "").strip()
        if chosen_type == "paired_comparison" and len(contrast) < 40:
            raise ValueError("missing contrast excerpt")

        raw_qs = obj.get("questions")
        questions: list[dict[str, str]] = []
        if isinstance(raw_qs, list):
            for idx, item in enumerate(raw_qs[:5], 1):
                if isinstance(item, dict) and str(item.get("prompt") or "").strip():
                    dim = str(item.get("dim") or "comprehension").strip()
                    if dim not in ("comprehension", "evidence", "craft", "reflection"):
                        dim = "comprehension"
                    questions.append(_q(
                        str(item.get("id") or f"q{idx}").strip(),
                        str(item.get("prompt")).strip(),
                        str(item.get("hint") or "").strip(),
                        dim,
                    ))
        if not questions:
            questions = _build_questions(uid, chosen_type, pm, spec)
        elif uid == "0.3" and chosen_type == "close_reading":
            # 确保 0.3 潜台词单元始终保留“双解比较证据强度”核心设问
            joined = "".join(q["prompt"] for q in questions)
            if not any(k in joined for k in ("两种", "双解", "证据强")):
                questions.append(
                    _q(
                        f"q{len(questions) + 1}",
                        "围绕上述留白提出两种合理读法，并比较哪一种读法在原文中的证据支撑更强。",
                        "对照多处细节比较强弱，排除与原文冲突的读法。",
                        "reflection",
                    )
                )

        raw_rub = obj.get("rubric_levels")
        default_rub = _build_default_rubric(uid, chosen_type, spec)
        if isinstance(raw_rub, dict):
            rubric_levels = {
                k: str(raw_rub.get(k) or default_rub[k]).strip()
                for k in ("fail", "pass", "excellent")
            }
        else:
            rubric_levels = default_rub

        genre = str(obj.get("genre") or (book or {}).get("genre") or "free").strip()
        if genre not in GENRE_MAP:
            genre = "free"

        raw_scaf = obj.get("scaffold")
        scaffold = (
            [str(s).strip() for s in raw_scaf if str(s).strip()][:5]
            if isinstance(raw_scaf, list) and any(str(s).strip() for s in raw_scaf)
            else _build_scaffold(spec, genre, chosen_type)
        )

        is_custom = bool(custom_clean)
        source = "custom" if is_custom else "ai"
        source_mode = "custom_excerpt" if is_custom else ("book" if (isinstance(book, dict) and str(book.get("title") or "").strip()) else "auto")
        source_label = str(obj.get("source_label") or "").strip() or (
            f"自定义选段 · {(book or {}).get('title') or '粘贴文本'}" if is_custom else f"AI 动态生成 · {spec.get('title') or uid}"
        )
        needs_review = _compute_needs_human_review(uid, excerpt, bool(obj.get("needs_human_review", False)))
        weak_list = [str(w).strip() for w in (weak_tags or []) if str(w).strip()][:5]

        return {
            "course": "literature",
            "unit_id": uid,
            "origin_unit": uid,
            "mode": "exam" if (mode == "exam" or uid.endswith(".exam")) else "lesson",
            "practice_mode": pm,
            "practice_mode_label": PRACTICE_MODES[pm]["label"],
            "task_type": chosen_type,
            "task_type_label": LIT_TASK_TYPE_LABELS.get(chosen_type, chosen_type),
            "source": source,
            "source_mode": source_mode,
            "source_label": source_label,
            "title": str(obj.get("title") or f"{spec.get('title') or uid} · {LIT_TASK_TYPE_LABELS.get(chosen_type, chosen_type)}").strip(),
            "objective": str(spec.get("objective") or ""),
            "skill_ids": list(spec.get("skill_ids") or []),
            "genre": genre,
            "material_family": str(obj.get("material_family") or (f"lit.custom.{uid}" if is_custom else f"lit.ai.{uid}")).strip(),
            "generated_excerpt": excerpt,
            "contrast_excerpt": contrast,
            "questions": questions,
            "rubric_levels": rubric_levels,
            "needs_human_review": needs_review,
            "scaffold": scaffold,
            "review_prompt": str(obj.get("review_prompt") or _build_review_prompt(uid, chosen_type)).strip(),
            "weak_reminders": weak_list,
            "tier_tags": copy.deepcopy(spec.get("tier_tags") or {}),
            "study_minutes": int(spec.get("study_minutes") or 35),
            "practice_minutes": int(spec.get("practice_minutes") or 60),
        }
    except Exception as exc:
        res = generate_literature_practice_local(uid, **local_kwargs)
        res["source"] = "local"
        res["fallback_note"] = f"AI 生成失败，已自动降级为本地练习引擎（{type(exc).__name__}）。"
        return res
