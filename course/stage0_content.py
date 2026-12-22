# -*- coding: utf-8 -*-
"""素养课程 Stage 0 试学内容：本地、原创、可复测的教学材料与活动。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

CONTENT_VERSION = "stage0-2026.1"


def _task(task_id: str, family: str, material: str, prompt: str, criteria: list[str], guidance: str) -> dict[str, Any]:
    return {
        "id": task_id,
        "material_family": family,
        "material": material,
        "prompt": prompt,
        "criteria": criteria,
        "answer_guidance": guidance,
    }


def _lesson(
    unit_id: str,
    title: str,
    objective: str,
    skills: list[str],
    demo: dict[str, str],
    guided: list[dict[str, str]],
    independent: list[dict[str, Any]],
    retests: list[dict[str, Any]],
    collection: list[str],
    practice: list[str],
    minutes: int = 20,
) -> dict[str, Any]:
    return {
        "unit_id": unit_id,
        "title": title,
        "objective": objective,
        "skill_ids": skills,
        "prerequisites": [],
        "estimated_minutes": minutes,
        "demo": demo,
        "guided_practice": guided,
        "independent_tasks": independent,
        "delayed_retests": retests,
        "daily_collection": collection,
        "practice": practice,
        "sources": [{"type": "original", "note": "OIT Stage 0 原创练习材料；无外部原文或录音依赖。"}],
    }


LITERATURE_STAGE0 = {
    "course": "literature",
    "version": CONTENT_VERSION,
    "units": {
        "0.1": _lesson(
            "0.1", "先看清发生了什么：概括与推断边界",
            "用两三句话概括文本明写的事件，并把文本事实与个人推断分开。",
            ["lit.s0.comprehension", "lit.s0.fact_inference"],
            {"material": "清晨，林岚把桌边第二把椅子推回去。她将两只杯子放进水槽，只给自己留下一片涂了果酱的面包。窗外的公交车驶过时，她看了一眼墙上的钟。",
             "steps": "①只记可观察事实：她收椅子、收杯子、吃面包、看钟。②概括事件，不补原因：她收拾桌面并留意时间。③‘她在等人’是推断；两只杯子支持‘可能为来客准备过’，却不能证明对方答应会来。④保留不确定性，比替角色宣布心情更忠实。",
             "pitfall": "把‘她失望地等了整夜’当作原文事实；原文既没写整夜，也没直接写失望。"},
            [{"id": "lit01-g1", "prompt": "把‘她为朋友准备了早餐’标成哪一类？说明证据强弱。", "hint_1": "这句话是不是原文逐字说出的？", "hint_2": "两只杯子能支持什么，不能证明什么？", "guidance": "这是有依据但不确定的推断：两只杯子提示可能为来客准备，不足以证明对象是朋友或早餐为对方准备。"},
             {"id": "lit01-g2", "prompt": "选出最忠实的概括。A. 林岚为爽约的朋友等了一夜。B. 林岚收拾桌面、吃了面包并看了钟。C. 林岚决定再也不见朋友。", "hint_1": "删掉原文没有提供的人物关系和时间。", "hint_2": "概括动作即可。", "guidance": "B。A、C都加入了文本没有交代的原因或决定。"}],
            [_task("lit01-i1", "lit.s0.01.family-a", "原创短文：‘小陶把两张车票折好，放进抽屉。门口的雨伞仍在滴水。他没有关灯。’", "写两句概括：一句只写事实；再给一种有证据但不确定的推断，并指出证据。", ["概括不添加事件", "推断明确标为可能", "证据对应车票或雨伞等细节"], "车票被收起、雨伞滴水、灯未关是事实；可能刚回来或正准备出门，但无法仅凭这些细节断定目的。"),
             _task("lit01-i2", "lit.s0.01.family-b", "原创短文：‘编辑把第三版稿纸压在书下。窗台上的茶已经凉了。她在页边写了一个问号。’", "区分两项文本事实与一项读者推断；说明哪项信息仍缺失。", ["至少两项事实", "推断不冒充事实", "说出缺少的信息"], "稿纸压在书下、茶凉、页边有问号是事实；她可能对某句存疑，但不知道具体原因、对象或后续决定。")],
            [_task("lit01-r1", "lit.s0.01.retest-a", "新素材：‘周牧把门口的鞋摆整齐，拿起桌上的纸条看了两遍，随后将它夹进词典。’", "完成事实/推断两栏，并写一句克制概括。", ["事实与推断分栏", "概括忠实", "不把看纸条的原因说成事实"], "他整理鞋、看纸条两遍并夹入词典；可能想保存或反复查看纸条，但文本未说明纸条内容。"),
             _task("lit01-r2", "lit.s0.01.retest-b", "新素材：‘广播响起时，阿禾停下擦黑板的动作。她把粉笔放回盒中，却没有走向门边。’", "说明文本明确写了什么、最容易过度推断的是什么。", ["动作复述准确", "至少一项合理推断", "标记推断边界"], "广播响时她停手、收粉笔、没有走向门边；不能因此断定她害怕、拒绝离开或在等某个人。")],
            ["摘一处今天读到的事实句，并注明它能支持的判断。", "记下一条你最初的推断，稍后补写‘还缺哪条证据’。"],
            ["任选手边一段文字，写一条不超过三句的事实概括；把推断另起一行并加‘可能’。"], 20),
        "0.2": _lesson(
            "0.2", "让判断有落点：摘录与证据",
            "准确摘录文本细节，说明它支持什么判断，并避免把证据说得过头。",
            ["lit.s0.quoting", "lit.s0.evidence"],
            {"material": "‘窗台上并排放着两只杯子，其中一只杯沿还沾着没擦净的糖渍。’",
             "steps": "①先提出可检验的小判断：桌边至少出现过两只杯子。②摘录‘并排放着两只杯子’作为直接证据。③糖渍能说明杯子使用过或未清理干净，但不能证明谁喝过。④引用原句后解释证据与判断的连接，不让引文代替解释。",
             "pitfall": "只贴一长段引文，不说明它与自己的判断有什么关系。"},
            [{"id": "lit02-g1", "prompt": "要支持‘窗边有两只杯子’，哪处证据最直接？", "hint_1": "找数量明确写出的短语。", "hint_2": "不必引用整句。", "guidance": "‘并排放着两只杯子’是直接证据。"},
             {"id": "lit02-g2", "prompt": "‘糖渍说明杯子属于客人’是否证据充分？", "hint_1": "文本写了糖渍，是否写了杯子主人？", "hint_2": "区分物件状态与人物身份。", "guidance": "不足。糖渍提示杯沿有残留，不能确定杯子属于谁。"}],
            [_task("lit02-i1", "lit.s0.02.family-a", "原创短文：‘柜台上，店员把找回的三枚硬币推到顾客面前。顾客数了一遍，没有收进口袋。’", "提出一个小判断，引用最短的准确证据，并解释证据的支持范围。", ["引文逐字准确", "解释与判断对应", "不臆测顾客动机"], "可判断店员推回三枚硬币、顾客数过但没有收进口袋；为何不收仍未知。"),
             _task("lit02-i2", "lit.s0.02.family-b", "原创短文：‘讲台上留着一支蓝笔。值日表的周三一栏被擦过，纸面起了毛边。’", "给出两种可能解释，各引用一处证据，并指出不能确认的部分。", ["两种读法均有原文锚点", "解释证据作用", "保留无法确认的信息"], "蓝笔可能刚被使用；周三栏被擦过可能是改动安排，也可能是清理笔迹。文本未交代是谁、为什么擦。")],
            [_task("lit02-r1", "lit.s0.02.retest-a", "新素材：‘花盆旁有一小撮湿土。窗户开着一条缝，桌上的日历停在六月。’", "选一项判断写成‘判断—引文—解释’，再指出一个证据盲区。", ["引用准确", "证据链清楚", "盲区真实存在"], "窗户开缝、土湿、日历停在六月是可引用细节；不能凭湿土断定是谁浇了花。"),
             _task("lit02-r2", "lit.s0.02.retest-b", "新素材：‘信封没有封口，里面的纸只露出半行字：‘明天之前……’桌面上没有邮票。’", "引用两项证据，说明它们能支持和不能支持的推断。", ["两处不同证据", "不补全省略内容", "说明边界"], "可判断信封未封、纸露出半行、桌面无邮票；无法知道信是否寄出、后文内容或收件人。")],
            ["保存一条准确短引文，附上‘它支持/不能证明’两栏。", "给自己的评语标出证据出处，练习删掉无证据的形容词。"],
            ["找手边一段 50–150 字文字，只引用一个短句，解释它支持的一个具体判断。"], 20),
        "0.3": _lesson(
            "0.3", "看见关系与顺序：谁做了什么，事情怎样变化",
            "按文本顺序梳理人物行动或观点关系，并用事件之间的连接解释变化。",
            ["lit.s0.sequence", "lit.s0.relationship"],
            {"material": "小满把椅子移到门边。阿远进来时先看了看空着的桌面，随后把手里的纸袋放在椅子上。小满没有接话，只把门轻轻带上。",
             "steps": "①依次列动作：移椅子→阿远进门、看桌面→放纸袋→小满没接话、关门。②把‘先后’和‘因果’分开：后发生不自动等于被前一动作造成。③两人可能有期待落差，但需要对话或前文支撑。④说明动作改变了场面，却不替人物下定论。",
             "pitfall": "因为动作紧挨着出现，就直接断言小满生气或阿远送礼失败。"},
            [{"id": "lit03-g1", "prompt": "按顺序排列：A. 纸袋放到椅子上；B. 小满移椅子；C. 阿远进来。", "hint_1": "先找文本开头。", "hint_2": "留意‘进来时’和‘随后’。", "guidance": "B→C→A。"},
             {"id": "lit03-g2", "prompt": "文本能证明阿远带来的是礼物吗？", "hint_1": "材料只写了容器，没有交代里面是什么。", "hint_2": "把物件与意图分开。", "guidance": "不能。只能说他带着纸袋，内容和用途未知。"}],
            [_task("lit03-i1", "lit.s0.03.family-a", "原创短文：‘会议开始前，柯然擦掉白板右侧的一行字。苏禾把椅子转向白板。主持人进门后，先关上了窗。’", "画出行动顺序，并选一处可能的关系解释，说明因果尚缺什么证据。", ["顺序准确", "行动者不混淆", "不把相关当因果"], "擦字、转椅、主持人进门并关窗按次序发生；不能确定主持人关窗是否回应谁的动作。"),
             _task("lit03-i2", "lit.s0.03.family-b", "原创短文：‘研究记录先写了‘样本变多’，下一行划去‘因此更准确’，改成‘需要继续核对来源’。页脚有两个不同颜色的日期。’", "概括观点怎样修正；指出文本明确显示的关系和仍待判断的部分。", ["指出删改方向", "准确概括谨慎程度变化", "不编造作者身份"], "观点从‘变多所以更准’改成继续核对来源；日期颜色不同，但用途不明。")],
            [_task("lit03-r1", "lit.s0.03.retest-a", "新素材：‘排练结束后，鼓手收起谱架。小提琴手把一页纸放在钢琴上，指挥没有拿走，只在旁边画了一个圈。’", "梳理动作顺序，写一个谨慎的人物关系观察，并列出替代解释。", ["动作次序正确", "关系观察有依据", "给出另一可能"], "指挥画圈表示注意到某处，但可能是标记、待确认或提醒，不足以推断赞同。"),
             _task("lit03-r2", "lit.s0.03.retest-b", "新素材：‘展柜标签被换到了下一件物品旁。管理员拿来尺子量了两次，参观者停下脚步回头看。’", "说明场景中什么改变、谁作出反应；不把读者猜测写成事实。", ["改变点明确", "行动者准确", "区分观察与推测"], "标签位置变化、管理员测量两次、参观者回头是事实；标签是否贴错、参观者是否困惑尚不确定。")],
            ["用三格记录一段阅读：开始状态—发生的动作—状态变化。", "把‘因为’句圈出来，检查文本是否真给了因果证据。"],
            ["给正在读的章节画一条三节点时间线，每个节点附一处原文动作。"], 22),
        "0.4": _lesson(
            "0.4", "写一则有证据的微短评",
            "整合忠实概括、短引文、解释和个人判断，写出有边界的微短评。",
            ["lit.s0.summary", "lit.s0.quoting", "lit.s0.review"],
            {"material": "夜里，值班员把走廊尽头的灯关掉。几秒后，他又走回来，重新按亮了那盏灯。门牌上的数字被擦得发白。",
             "steps": "①概括：值班员关灯后又折返开灯。②引文：‘又走回来，重新按亮’准确呈现了重复动作。③判断：这让读者注意到门牌，但无法断定他是看不清还是在等人。④微短评的骨架：文本写了什么→细节如何产生效果→我的判断及证据边界。",
             "pitfall": "把‘他担心有人迷路’写成作者确定的意思，而没有给文本证据。"},
            [{"id": "lit04-g1", "prompt": "哪句更像有证据的微短评？A. 这一段非常感人，因为很有感觉。B. ‘又走回来’让重复动作显眼；门牌被擦白或许提示辨认困难，但原因未明。", "hint_1": "看有没有具体词句。", "hint_2": "看结论是否超过证据。", "guidance": "B。它指出词句、解释作用并保留不确定性。"},
             {"id": "lit04-g2", "prompt": "给短评补上原文锚点：‘人物似乎犹豫不决，因为____。’", "hint_1": "找动作前后是否反复或停顿。", "hint_2": "可用‘关掉后又走回来’。", "guidance": "可补‘他把灯关掉后又走回来重新按亮’，但‘犹豫’仍是解释，应标为‘似乎’并承认其他可能。"}],
            [_task("lit04-i1", "lit.s0.04.family-a", "原创短文：‘邮递员把包裹放在门口，核对了一遍门牌，又把它提回车上。他在登记本上写下一个时间。’", "写 100–160 字微短评：概括动作、引用一处细节、解释效果，并提出一个有边界的判断。", ["概括忠实", "引文准确且解释作用", "判断有依据并保留边界"], "可以讨论‘核对门牌’与‘提回车上’形成的悬念；文本没有说明包裹为何带走。"),
             _task("lit04-i2", "lit.s0.04.family-b", "原创短文：‘合唱结束后，领唱没有鞠躬。她把谱页翻到空白背面，写下两个音符，才合上文件夹。’", "写一则短评，至少包括一处事实、短引文、一个效果判断和另一种可能解释。", ["四个组成部分齐备", "证据与效果相连", "另一解释不与文本冲突"], "可写‘写下两个音符’将注意力从谢幕转到仍未完成的音乐念头；也可能只是记录提醒，文本未说明。")],
            [_task("lit04-r1", "lit.s0.04.retest-a", "新素材：‘雨停后，门卫把湿脚印拖到台阶外。楼上有扇窗亮着，他抬头看了一次，继续收伞。’", "完成一段 100–160 字短评，说明细节效果与判断限度。", ["有概括/引文/解释/边界", "不把亮灯者身份当事实", "表达连贯"], "抬头看亮窗可引出注意或等待等可能性，但不能确定窗后是谁。"),
             _task("lit04-r2", "lit.s0.04.retest-b", "新素材：‘木匠把最后一颗钉子放在桌上，没有敲进去。他退后半步，摸了摸柜门边缘。’", "写短评，提出两种合理读法，并比较哪种更贴近现有细节。", ["两种解释都有文本依据", "比较证据强弱", "不要求猜中唯一答案"], "可能是在检查柜门，也可能在暂缓收尾；摸边缘更直接支持检查动作，原因仍未明。")],
            ["把今天的一条判断整理成‘概括—证据—解释—边界’四行卡。", "收藏一处你愿意重读的细节，并写下至少两种可能作用。"],
            ["选一个不超过 200 字的片段，先写 80–120 字初稿，隔天依据一项评分标准修订并保留两版。"], 25),
    },
    "exam": {
        "unit_id": "0.exam", "title": "Stage 0 综合检验：忠实阅读与有据表达",
        "skill_ids": ["lit.s0.comprehension", "lit.s0.fact_inference", "lit.s0.quoting", "lit.s0.relationship", "lit.s0.review"],
        "coverage": ["忠实概括", "事实与推断", "准确引用", "行动顺序与关系", "有边界的短评"],
        "independent_tasks": [
            _task("lit0-exam-a", "lit.s0.exam.family-a", "原创短文：‘展览结束前，工作人员取下墙上的标签。她检查钉孔，随后把一张没有文字的卡片放在原处。’", "写 120–180 字分析：概括事件，引用细节，区分事实/推断，并提出一个替代解释。", ["事实准确", "引文对应", "推断有据且有限", "替代解释可检验"], "标签被取下、检查钉孔、放无字卡片是事实；原因未知。"),
            _task("lit0-exam-b", "lit.s0.exam.family-b", "原创短文：‘厨房的计时器响了两次。炉火已经熄灭，锅盖却留着一道缝。桌边的便笺只写了‘先别动’。’", "给出不超过 180 字短评，分析一个细节的效果，并标出无法从文本确认的信息。", ["短评结构完整", "细节解释合理", "不虚构人物/原因"], "计时器响、炉火熄、锅盖留缝、便笺留字是事实；是谁写的、为何先别动仍未知。"),
        ],
        "delayed_retests": [
            _task("lit0-exam-r1", "lit.s0.exam.retest-a", "新素材：‘候车厅里，广播叫出一个站名。老人把手提袋放下，翻开车票，又把袋子提回膝上。’", "独立完成事实/推断表与 80 字短评。", ["两项事实", "一条有边界推断", "证据明确"], "袋子放下又提起、翻车票是事实；老人可能核对行程，原因未明。"),
            _task("lit0-exam-r2", "lit.s0.exam.retest-b", "新素材：‘排版员删掉标题末尾的句号，在旁边写了‘再读一遍’。屏幕右上角显示保存成功。’", "说明修改事实和可能目的，判断证据能支持到哪一步。", ["准确概括", "不扩张目的", "有证据边界"], "标题句号被删、旁写提醒、文件已保存；‘再读一遍’可能要求复核文本，不能证明改动原因。"),
        ],
        "sources": [{"type": "original", "note": "原创综合检验材料；提交前不展示参考要点。"}],
    },
}

MUSIC_STAGE0 = {
    "course": "music", "version": CONTENT_VERSION,
    "units": {
        "0.1": _lesson(
            "0.1", "找到琴键与拍点：先建立坐标",
            "根据黑键分组定位 C/F，理解中央 C、全音/半音和稳定拍点。",
            ["music.s0.keyboard", "music.s0.beat", "music.s0.touch"],
            {"material": "原创四拍练习：C4(1拍) — D4(1拍) — E4(2拍)，四拍结束后再重复。", "steps": "①先找两个黑键一组，紧邻其左侧白键是 C。②定位中央 C4，再向右逐键数 D4、E4。③用均匀脉冲数 1-2-3-4，音符时值占几拍就持续几拍。④先慢速单手弹/唱拍，再试 60 BPM；不追求响，动作放松。", "pitfall": "把节拍器滴答和音符起音都当成必须重击；拍点稳定不等于每音同样重。"},
            [{"id":"mu01-g1","prompt":"在键盘图/实琴上找到每组两个黑键左边的白键，并指出中央 C。","hint_1":"先数黑键成组，不要从键盘最左端猜。","hint_2":"中央 C 靠近键盘几何中心，音名为 C4。","guidance":"正确定位每组 C；可用 MIDI 音高 60 核对中央 C4。"},{"id":"mu01-g2","prompt":"用手拍出 1、2、3、4；在第 1 拍弹 C4，第 2 拍弹 D4，E4 保持 2 拍。","hint_1":"先口数，手掌只负责保持脉冲。","hint_2":"最后一个音持续到第 4 拍结束。","guidance":"拍点等距，起音依次在第 1、2、3 拍，E4 持续两拍。"}],
            [_task("mu01-i1","music.s0.01.family-a","原创节奏：四分音符、四分音符、二分音符；音高 C4-D4-E4。","不看示范，口数并弹/哼一遍；说明每个音起拍和持续拍数。",["四拍均匀", "音高顺序正确", "E4 持续两拍"],"起音在 1、2、3 拍；最后音占 2 拍。"),_task("mu01-i2","music.s0.01.family-b","原创节奏：二分音符 C4，随后两个四分音符 G4、E4。","以 60 BPM 录制或自我拍点检查，找出一次可能的抢拍/拖拍并修订。",["第一音占2拍", "后两音各1拍", "有回听或拍点检查"],"不要求设备分数；可用手拍和口数进行检查。")],
            [_task("mu01-r1","music.s0.01.retest-a","新序列：F4(1拍)-A4(1拍)-G4(2拍)。","隔日定位并演奏/唱出序列，保持均匀四拍。",["定位音名", "时值正确", "脉冲稳定"],"F4、A4、G4，G4 两拍。"),_task("mu01-r2","music.s0.01.retest-b","新序列：E4(2拍)-D4(1拍)-C4(1拍)。","无需看提示完成，并指出 C4 与两/三个黑键组的关系。",["音高顺序准确", "时值准确", "定位理由正确"],"C 在两个黑键组左侧；E-D-C 的时值为 2-1-1。")],
            ["记下今天最容易找错的一个音名与纠正线索。","记录一次拍点稳定的练习速度，不用只记最快速度。"],["无键盘：画出两组黑键并标 C；用口数或敲击完成节奏。","有键盘：慢速弹两遍，第二遍减少不必要的手腕抬起。"],20),
        "0.2": _lesson(
            "0.2", "看懂高音谱与八分音符",
            "以谱表锚点读出 C4–C5 范围内短旋律，稳定演奏八分音符并区分连断。",
            ["music.s0.treble", "music.s0.eighth", "music.s0.articulation"],
            {"material":"原创旋律（高音谱号）：C4(四分)-D4(八分)-E4(八分)-G4(四分)-E4(四分)，4/4。","steps":"①高音谱五线从下到上 E4-G4-B4-D5-F5；线间 F4-A4-C5-E5。②先认 C4 下加一线与 G4 第二线作锚点，再读邻近音。③八分音符各占半拍，两枚填满一拍；口数‘1-and-2-and’。④连奏音间相接但不重叠；断奏短而清楚，不靠砸键。","pitfall":"看到音符密就提速；八分音符仍然服从底层均匀拍。"},
            [{"id":"mu02-g1","prompt":"把高音谱线从下到上口述，并指出中央 C 所在位置。","hint_1":"线上的音按 E-G-B-D-F。","hint_2":"C4 位于谱表下方的加线。","guidance":"线 E4/G4/B4/D5/F5；中央 C4 为下加一线。"},{"id":"mu02-g2","prompt":"将一拍拆成两个均匀八分音符，先弹后断奏，再连奏。","hint_1":"先用‘1-and’等分。","hint_2":"连奏改变连接，不改变时值。","guidance":"每对总时长仍为一拍；断奏有间隙，连奏尽量衔接。"}],
            [_task("mu02-i1","music.s0.02.family-a","新谱序：D4-E4(各八分)，F4(四分)，G4(四分)，A4-B4(各八分)。","标出八分音符分组并视奏/唱奏；不要求背谱。",["高音谱音名准确", "半拍均匀", "不因换手停拍"],"D-E 占 1 拍；F、G 各占 1 拍；A-B 占 1 拍，共 4 拍。"),_task("mu02-i2","music.s0.02.family-b","新谱节奏：四分、八分+八分、四分、四分；音高 G4-A4-B4-D5-E5。","先标拍号下的起拍，再演奏；选择连奏或断奏并说出理由。",["节奏合计4拍", "起拍定位正确", "触键选择可听出"],"两枚八分合计一拍；触键方案不唯一，需让听者辨认差异。")],
            [_task("mu02-r1","music.s0.02.retest-a","新谱：E4-F4(八分)，A4(四分)，G4-F4(八分)，E4(四分)。","隔日读谱并口述最低/最高音与拍点。",["音高辨认准确", "八分音符均匀", "范围说明准确"],"最低 E4，最高 A4。"),_task("mu02-r2","music.s0.02.retest-b","新谱：C5(四分)-B4-A4(八分)-G4(四分)-E4(四分)。","不看范例独立演奏或唱名，最后指出一次读谱依据。",["音名顺序准确", "节奏正确", "锚点推导有效"],"从 C5 线间向下读 B4 线、A4 间、G4 线、E4 下线。")],
            ["收藏一条读谱锚点口诀，并附自己画的小谱表。","记录一次连奏与断奏的听感差异。"],["无键盘：写出音名和节奏，再拍手唱名。","有键盘：先单手慢速，再保持节拍录一遍并回听。"],22),
        "0.3": _lesson(
            "0.3", "进入低音谱与升降号：把大谱表连起来",
            "读低音谱锚点，理解相邻半音和临时升降号，并演奏 C 大调音阶片段。",
            ["music.s0.bass", "music.s0.accidental", "music.s0.c_major"],
            {"material":"原创音型：低音谱 C3(二分)-G3(二分)，随后高音谱 C4-D4-E4-F4-G4。","steps":"①低音谱线自下而上 G2-B2-D3-F3-A3；中间线 D3，F3 在第四线。②大谱表中央 C4 是连接高低音区的共同锚点。③半音是键盘上紧邻的两个键；白键 E-F、B-C 已相邻半音。④升号提高半音，降号降低半音，还原号取消当前小节相关临时变化。⑤C 大调音阶 C-D-E-F-G-A-B-C 不用黑键。","pitfall":"把升号当成‘下一个黑键’；E 到 F、B 到 C 之间没有黑键。"},
            [{"id":"mu03-g1","prompt":"低音谱从下到上读出五条线，并指出 F3 与中央 C4。","hint_1":"线 G-B-D-F-A。","hint_2":"F3 是第四线；C4 位于谱表上方邻接加线。","guidance":"G2、B2、D3、F3、A3；中央 C4 是高低音谱表连接锚点。"},{"id":"mu03-g2","prompt":"C-D-E-F-G-A-B-C 中哪两组自然相邻音是半音？","hint_1":"检查音名之间是否夹着黑键。","hint_2":"记住 E-F、B-C。","guidance":"E-F 与 B-C 为半音；其余相邻白键音名间隔一个全音。"}],
            [_task("mu03-i1","music.s0.03.family-a","低音谱新序列：A2-C3-E3-G3；高音谱：B3-C4-D4。","分别写音名和谱线/间位置，并圈出跨谱表锚点。",["音名正确", "谱号不混淆", "C4定位正确"],"中央 C4 是高音谱下加线、低音谱上加线附近的共同参照。"),_task("mu03-i2","music.s0.03.family-b","C 大调片段：G-A-B-C；随后把 E 临时升高半音再弹 E。","标记音程方向和临时记号含义；说明升 E 是否就是常规 C 大调音阶音。",["音阶顺序正确", "升号提高半音", "区分调内音与变化音"],"升 E 是临时变化音，不属于自然 C 大调音阶集合；具体小节作用依记谱规则。")],
            [_task("mu03-r1","music.s0.03.retest-a","低音谱新序列：F3-A3-C4；变化音：B♭3-B3。","隔日读出音名并说明两个 B 的键位差异。",["谱号音名准确", "降号/还原概念准确", "差异半音说明正确"],"B♭3 比 B3 低半音。"),_task("mu03-r2","music.s0.03.retest-b","高音谱新序列：D4-E4-F4-G4；低音谱：C3-F3。","读谱后选出半音关系并说明判断依据。",["两谱号切换准确", "识别 E-F", "能说明黑键分布规则"],"E-F 相邻半音；相邻音高关系不总需要黑键。")],
            ["保存一条自己常混淆的低音谱锚点。","记录今天遇到的升/降/还原记号及其作用范围。"],["无键盘：画大谱表并标低音线、中央 C 和 E-F/B-C。","有键盘：单手慢弹 C 大调上行/下行，听清两个自然半音。"],24),
        "0.4": _lesson(
            "0.4", "两只手开始合作：音程、三和弦与声部平衡",
            "识别二到五度和大小三和弦，保持左手支撑与右手旋律同时进行。",
            ["music.s0.intervals", "music.s0.triads", "music.s0.coordination"],
            {"material":"原创四小节骨架（每小节4拍）：左手 C3 持4拍，右手 C4-D4-E4-G4 各1拍；左手 G2 持4拍，右手 E4(1拍)-D4(1拍)-C4(2拍)；左手 F2 持4拍，右手 A4-G4-E4-D4 各1拍；左手 C3 持4拍，右手 C4 持4拍。","steps":"①认音程：C-D 二度、C-E 三度、C-F 四度、C-G 五度。②C-E-G 是大三和弦；C-E♭-G 是小三和弦，差别在三音。③左手先单独练长音，右手再单独练旋律。④合手时左手在每小节第一拍落键、维持4拍；右手读自己的节奏。⑤先慢后稳，无法同步时拆成两小节，不必硬追速度。","pitfall":"用左手重音盖住旋律，或因右手错音就停掉整个脉冲。"},
            [{"id":"mu04-g1","prompt":"听/看 C-E 与 C-G：哪个音程更宽？它们分别是几度？","hint_1":"数包含首尾两个音名。","hint_2":"C-D-E 是三度；C-D-E-F-G 是五度。","guidance":"C-E 为三度，C-G 为五度；五度更宽。"},{"id":"mu04-g2","prompt":"比较 C-E-G 与 C-E♭-G，哪一组是小三和弦？","hint_1":"只比较根音到三音。","hint_2":"E♭ 比 E 低半音。","guidance":"C-E♭-G 是小三和弦，C-E-G 是大三和弦。"}],
            [_task("mu04-i1","music.s0.04.family-a","新双手任务：左手 F3(四拍)；右手 F4-A4-C5-A4，各音一拍。","分手练习再合手；标出大三和弦并说明保持拍点的方法。",["左手长音完整", "右手时值准确", "声部层次清楚"],"F-A-C 为大三和弦；右手依次四个四分音符，恰好四拍。"),_task("mu04-i2","music.s0.04.family-b","新双手任务：左手 G2(四拍)；右手 G4-B♭4-D5 同时按下并保持四拍。","演奏或唱读，辨别小三和弦；描述一次双手协调策略。",["G-B♭-D辨认为小三", "两手各自时值正确", "说明分手/节拍策略"],"G-B♭-D 为小三和弦；右手和弦与左手低音均保持四拍；无键盘时可标谱和唱音名，演奏项记未测。")],
            [_task("mu04-r1","music.s0.04.retest-a","新配合：左手 D3 持续四拍；右手 D4-F♯4-A4-D4，各一拍。","隔日先读右手和弦，再完成双手/替代任务。",["大三和弦准确", "左右手节奏各自正确", "设备缺失不误判"],"D-F♯-A 为大三和弦；右手四个音各一拍，左手持续四拍。"),_task("mu04-r2","music.s0.04.retest-b","新配合：左手 A2 持续四拍；右手 A4-C5-E5-A4，各一拍。","判别和弦性质并比较旋律声部与低音支撑。",["小三和弦准确", "声部角色说明清楚", "至少一次稳定拍点"],"A-C-E 为小三和弦；右手四音各一拍，左手是四拍支撑。")],
            ["记录哪只手在合奏中最容易抢拍，并记下一个分手练习方案。","保存一段你能辨出大小三和弦色彩的音程/和弦观察。"],["无键盘：写音程、和弦音名并轻拍四拍；演奏证据标未测。","有键盘：左手长音与右手三音型各练两遍，再合手一次。"],26),
    },
    "exam": {
        "unit_id":"0.exam", "title":"Stage 0 综合检验：读谱、节拍与双手基础",
        "skill_ids":["music.s0.keyboard","music.s0.beat","music.s0.treble","music.s0.eighth","music.s0.bass","music.s0.accidental","music.s0.c_major","music.s0.intervals","music.s0.triads","music.s0.coordination"],
        "coverage":["键盘定位与稳定拍点","高音谱和八分音符","低音谱与自然半音/变化记号","音程与大小三和弦","双手协调；设备缺失时分别标未测"],
        "independent_tasks":[
            _task("mu0-exam-a","music.s0.exam.family-a","原创材料：4/4；高音旋律 E4(四分)-G4(八分)-A4(八分)-C5(二分)；低音 C3(四拍)。","不看课程范例完成读谱和节奏分析，再演奏/唱读并说明声部关系。",["拍数合计4拍", "高音谱读音正确", "低音角色理解", "实弹缺失时明确未测"],"G和A各半拍，E一拍，C5两拍；低音支撑。"),
            _task("mu0-exam-b","music.s0.exam.family-b","原创材料：低音谱 F3-A3-C4；高音谱 B4-C5；变化音 A♭4-A4。","标谱并解释半音/和弦信息，选择一种可行的单手或双手演奏安排。",["谱号辨识正确", "A♭与A相差半音", "F-A-C和弦性质正确", "演奏任务按设备条件标记"],"F-A-C 大三；A♭比A低半音。"),
        ],
        "delayed_retests":[_task("mu0-exam-r1","music.s0.exam.retest-a","新材料：左手 D3 四拍，右手 F4-E4-D4-C4 各一拍。","独立完成节拍、音名、声部观察。",["4拍不漏", "读谱正确", "说明未测项"],"右手每音一拍；左手持续四拍。"),_task("mu0-exam-r2","music.s0.exam.retest-b","新材料：高音 C4-E4-G4，低音 C3；另给 F3-E3 半音对照。","指出音程/和弦并选择一项设备无关的独立检验。",["三和弦性质准确", "半音关系准确", "选择合理替代"],"C-E-G 大三；F-E 相差半音。")],
        "sources":[{"type":"original","note":"原创符号与音高任务；不依赖版权音频，播放音由 OIT 本地引擎生成。"}],
    },
}

ENGLISH_STAGE0 = {
    "course":"english", "version":CONTENT_VERSION,
    "units": {
        "0.1": _lesson(
            "0.1","把常见搭配说自然：动词、名词与介词","用高频动宾搭配和时间/地点介词表达一段清楚的日常计划。",
            ["english.s0.collocation","english.s0.preposition"],
            {"material":"Mina’s Saturday note: ‘I’ll make breakfast, do the laundry, and meet Jo at the library. We can have lunch nearby. I need to take the 4:10 bus home.’",
             "steps":"①把动词和搭配一起记：make breakfast、do the laundry、have lunch、take the bus。②先圈事件，再看介词：at the library 指具体地点；at 4:10 指钟点；on Saturday 指星期几。③不要逐字把中文‘做/搭/在’硬套到英文。④搭配服务于意思，替换词要检查常见度和语境。",
             "pitfall":"把 learn knowledge、do a decision、in Saturday 当成自然搭配。"},
            [{"id":"en01-g1","prompt":"选自然搭配：A. do breakfast / B. make breakfast；A. take a bus / B. ride a bus when using public transport generally.","hint_1":"先看名词通常和哪个动词搭配。","hint_2":"早餐常用 make；公交常用 take。","guidance":"make breakfast 和 take a bus。ride a bus 也可成立，但语境和地区习惯不同；题目不应把所有可接受变体当错。"},{"id":"en01-g2","prompt":"补介词：We meet ___ Saturday ___ the library ___ 4:10.","hint_1":"星期、具体地点、钟点分别归类。","hint_2":"on + day；at + place/time。","guidance":"on Saturday at the library at 4:10。"}],
            [_task("en01-i1","english.s0.01.family-a","New context: ‘After work, Leo ___ dinner, ___ the dishes, and ___ the train at 7:20.’","选择或写出自然搭配，并用两句描述一个类似的晚间安排。",["搭配符合英语常用法", "介词/时间清楚", "句意可理解"],"可能用 makes dinner, does the dishes, takes the train；允许语境合理的同义表达。"),_task("en01-i2","english.s0.01.family-b","New context: ‘The group meets ___ Friday ___ Room 3, then has coffee ___ noon.’","完成介词并解释 day/place/time 三者区别。",["on/at选择正确", "能说出搭配依据", "不靠整句背诵"],"on Friday, in Room 3, at noon。地点若为活动/聚会也可用 at Room 3；评分应看语境。")],
            [_task("en01-r1","english.s0.01.retest-a","New context: ‘I ___ a photo, ___ my homework, and ___ lunch before the museum opens.’","不看范例补全搭配并写出一句安排。",["make/take/do/have搭配自然", "意思清楚", "未复用原句"],"take a photo, do my homework, have lunch。"),_task("en01-r2","english.s0.01.retest-b","New context: ‘The appointment is ___ Tuesday ___ 9:30 ___ the clinic.’","完成时间地点表达并说明各介词作用。",["星期/钟点/机构表达清楚", "解释有区分", "自然表达"],"on Tuesday at 9:30 at the clinic；in the clinic 也可指建筑物内部。")],
            ["保存一个自己常用的 verb+noun 搭配并写一个真实新句。","记录一组易混介词并注明它们对应的时间/地点类型。"],["写三句明日计划；圈出动词搭配和时间介词。","朗读计划并检查听起来是否像自然搭配，而非逐字翻译。"],20),
        "0.2": _lesson(
            "0.2","把句子搭起来：主谓与基础时态","写出主谓完整的简单句，并按时间关系选择一般现在、一般过去或现在完成时。",
            ["english.s0.subject_verb","english.s0.tense","english.s0.article"],
            {"material":"‘Nora usually walks to work. Yesterday, she took the bus because it rained. She has used this route before, so she knows where to get off.’",
             "steps":"①每个完整句先找主语和谓语：Nora walks；she took；she has used。②习惯用一般现在时；明确结束的 yesterday 用一般过去时；与现在经验相关的 before 可用现在完成时。③because 引出原因，不要在同一句再加 so。④时态选择要由时间和语境支持，不是看到某个词就机械替换。",
             "pitfall":"漏掉句子主语，或写出 Yesterday she take the bus。"},
            [{"id":"en02-g1","prompt":"修正：‘Yesterday my brother go to the market and buy apples.’","hint_1":"Yesterday 指已经结束的过去。","hint_2":"两个并列动作都用过去式。","guidance":"Yesterday my brother went to the market and bought apples。"},{"id":"en02-g2","prompt":"合并并选择适当时态：‘I know this song. I heard it before.’","hint_1":"强调现在仍有的经验。","hint_2":"可用 have heard。","guidance":"I know this song; I’ve heard it before。也可以结合具体过去时间改为 heard。"}],
            [_task("en02-i1","english.s0.02.family-a","New context: ‘Every Sunday, Kim ___ (call) her aunt. Last Sunday, the call ___ (last) twenty minutes.’","完成句子，标出习惯与具体过去事件；再写一句自己的 routine。",["主语明确", "时态和时间一致", "谓语完整"],"Kim calls; the call lasted。"),_task("en02-i2","english.s0.02.family-b","New context: ‘We ___ (visit) the new gallery twice, but we ___ (not go) there last weekend.’","选择时态并解释与现在经验/明确过去时间的关系。",["现在完成与过去时区分合理", "否定结构完整", "解释指向语境"],"have visited / didn’t go。")],
            [_task("en02-r1","english.s0.02.retest-a","New context: ‘My cousins ___ (live) here for years. In 2022, they ___ (move) to this street.’","独立改写两句并说明时间线。",["主谓一致", "时态有依据", "句子完整"],"have lived / moved，取决于仍居住的语境。"),_task("en02-r2","english.s0.02.retest-b","New context: ‘At the moment, Eli ___ (fix) a lamp. He ___ (repair) two lamps last month.’","完成句子并指出一般过去的明确时间。",["时态对照明确", "谓语形式正确", "不遗漏主语"],"is fixing / repaired。")],
            ["保存一个自己改正的主谓或时态错误，写出错因而不只抄答案。","记录一个一般过去与现在完成对照例句。"],["用三句写一件小事：平常如何做、昨天做了什么、现在有什么经验。"],22),
        "0.3": _lesson(
            "0.3","开口请求更得体：选择合适的礼貌程度","根据对象和情境提出清楚、可回答的请求，并对接受/拒绝作自然回应。",
            ["english.s0.request","english.s0.politeness","english.s0.response"],
            {"material":"Roommate: ‘Could you keep the window open for a few minutes? The paint smell is still strong.’ Reply: ‘Sure—I’ll leave it open until the room airs out.’",
             "steps":"①先看关系与负担：熟悉室友，短时间开窗，直接礼貌即可。②Could you…? 清楚表达请求；原因帮助对方理解，不必过度道歉。③答复既确认动作也保留条件。④面对较正式对象可以用 Would it be possible to…?；正式不等于越长越礼貌。",
             "pitfall":"只说 Do this!，或堆叠多重道歉让请求含糊。"},
            [{"id":"en03-g1","prompt":"给同事请求延后五分钟开始会议，选一个自然开头并补一句原因。","hint_1":"先说具体请求。","hint_2":"Could we start five minutes later? 足够清楚。","guidance":"Could we start five minutes later? I’m just waiting for one participant to join. 可接受不同自然表达。"},{"id":"en03-g2","prompt":"朋友说 ‘Could you send me the notes?’ 写一个接受答复，再写一个无法立刻完成但提出时间的答复。","hint_1":"答复要直接回应请求。","hint_2":"不能马上时给可执行时间。","guidance":"Sure, I’ll send them tonight. / I can’t send them right now, but I’ll share them after lunch."}],
            [_task("en03-i1","english.s0.03.family-a","Context: You are asking a librarian for help finding a book while the desk is busy.","写一句合适请求，并写一个对方暂时忙碌时的跟进回应。",["对象/场景得体", "请求具体", "跟进不施压"],"Could you help me find… when you have a moment? I can wait. 等价表达可接受。"),_task("en03-i2","english.s0.03.family-b","Context: A close friend asks you to lend a charger, but you need it for a call in ten minutes.","表达拒绝，并提出一个真实可行的替代方案。",["清楚回应", "理由简短", "替代方案具体且不虚构承诺"],"I need it for a call right now, but I can lend it to you afterward. 只需在确实可行时提出。")],
            [_task("en03-r1","english.s0.03.retest-a","Context: You need a teammate to resend a file because the attachment is missing.","用一句话请求重发，再写对方说稍后处理时的确认回复。",["请求清楚", "语气合适", "回应确认时间/下一步"],"Could you resend the file when you get a chance? / No problem—I’ll check again this afternoon."),_task("en03-r2","english.s0.03.retest-b","Context: A neighbor asks you to turn music down while you are studying.","写一个立即回应和一个需要解释/协商的回应。",["承认对方请求", "回应可执行", "不把缓和语当空话"],"Sure, I’ll turn it down. / I can lower it now; would headphones work better after 9? 情境应真实可执行。")],
            ["收藏一条你会在真实场景使用的请求句，标记熟悉/正式对象。","记录一条礼貌拒绝并提供替代方案的句子。"],["分别写给朋友和工作人员一个同样目标的请求，比较语气差异。","朗读自己的请求，检查请求内容是否明确到能直接答复。"],22),
        "0.4": _lesson(
            "0.4","把原因和转折接起来：表达关系而不堆连接词","用简单连接词说明原因、结果和转折，保持句子逻辑清楚并避免 because…so 双重连接。",
            ["english.s0.cause", "english.s0.contrast", "english.s0.coherence"],
            {"material":"‘The bus was delayed, so I arrived after the doors closed. I had left home early, but roadwork slowed traffic near the bridge. I’ll check the route before I leave next time.’",
             "steps":"①原因：roadwork slowed traffic。②结果：The bus was delayed, so… ③转折：I had left early, but… ④because 和 so 不必在同一因果结构里双放：Because the bus was delayed, I arrived late；或 The bus was delayed, so I arrived late。⑤让每个连接词表示真实关系，不为凑复杂度而堆词。",
             "pitfall":"写成 Because the bus was late, so I arrived late。"},
            [{"id":"en04-g1","prompt":"改正：‘Because the room was noisy, so we moved outside.’","hint_1":"保留 because 或 so 其中一个。","hint_2":"两种改法都能成立。","guidance":"Because the room was noisy, we moved outside. / The room was noisy, so we moved outside."},{"id":"en04-g2","prompt":"选择表示转折的连接方式：‘I wanted to walk. ___, it started raining.’","hint_1":"第二句改变了第一句计划。","hint_2":"However 或 but，按句法连接。","guidance":"I wanted to walk. However, it started raining. / I wanted to walk, but it started raining."}],
            [_task("en04-i1","english.s0.04.family-a","New context: ‘The café was full. We chose a bench outside. It was colder than we expected.’","写三句短段，分别表达原因/结果与转折，避免重复连接词。",["因果方向正确", "转折清楚", "连接词句法自然"],"The café was full, so we sat outside. However, it was colder than we expected. 多种表达可接受。"),_task("en04-i2","english.s0.04.family-b","New context: ‘I set an alarm. My phone battery ran out overnight. I still woke up on time.’","用 because 或 so 表达一个因果关系，并指出哪两件事之间没有文本支持的因果。",["连接词关系合理", "不编造原因", "识别无充分因果"],"手机没电导致闹钟失效可能合理，但原文没写闹钟是否响；按时醒来也未说明原因。应保留不确定性。")],
            [_task("en04-r1","english.s0.04.retest-a","New context: ‘The library closed early. I borrowed an e-book instead. The screen was hard to read in the sun.’","写两句包含因果和转折的简短表达。",["因果方向准确", "转折自然", "没有双重因果连接"],"The library closed early, so I borrowed an e-book. However, the screen was hard to read outside."),_task("en04-r2","english.s0.04.retest-b","New context: ‘The recipe looked simple. I missed one step. The bread still turned out well.’","写一组因果/转折句，说明你选择连接词的理由。",["关系与连接词匹配", "语法结构自然", "理由清楚"],"Although I missed one step, the bread still turned out well. / I missed one step, but the bread…")],
            ["收藏一组 because/so 的两种正确改写。","保存一个转折句并注明前后信息的关系。"],["写一个四句小段：背景、原因、结果、转折或补充；检查连接词是否重复。"],24),
    },
    "exam": {
        "unit_id":"0.exam","title":"Stage 0 综合检验：自然、清楚、合乎情境",
        "skill_ids":["english.s0.collocation","english.s0.preposition","english.s0.subject_verb","english.s0.tense","english.s0.request","english.s0.politeness","english.s0.cause","english.s0.contrast"],
        "coverage":["动宾搭配与时间地点介词","完整主谓和基础时态","礼貌请求与回应","因果转折连接"],
        "independent_tasks":[
            _task("en0-exam-a","english.s0.exam.family-a","New context: ‘On Thursday, Priya ___ (take) a train to the coast. She ___ (pack) lunch because the café ___ (be) closed.’","写 4–6 句行程更新，正确使用过去时、搭配与因果，并给一条可选的礼貌请求。",["至少三句主谓完整", "过去时有依据", "搭配/介词自然", "因果明确"],"Possible: Priya took the train… packed lunch because the café was closed. 请求句不强制套模板。"),
            _task("en0-exam-b","english.s0.exam.family-b","New context: A teammate needs the draft today; you can finish the introduction now but need the figures checked tomorrow.","写一段简短回复：说明现状、提出可执行安排、表达一个原因或转折。",["任务点回应", "礼貌清楚", "时态/主谓正确", "因果或转折合理"],"I can send the introduction today, but I need until tomorrow to verify the figures. 多种自然表达接受。"),
        ],
        "delayed_retests":[_task("en0-exam-r1","english.s0.exam.retest-a","New context: ‘Our club ___ (meet) at 6 on Monday. Last week, we ___ (start) late because the room ___ (be) locked.’","隔日写三句通知，包含习惯/明确过去和一个因果关系。",["时态区分", "主谓一致", "连接词自然"],"meets / started / was；避免 because…so。"),_task("en0-exam-r2","english.s0.exam.retest-b","New context: Your manager asks for a copy of a report, but the final page is still being checked.","写一个礼貌回应，说明可先发送什么、剩余部分何时补上，并给出一句自然的后续确认。",["请求/回应语用得体", "安排明确", "搭配自然"],"I can send the first section now and share the final page after I finish checking it. 多种自然表达均可。")],
        "sources":[{"type":"original","note":"原创短情境与英文任务；音频由本地 TTS 可选生成，文字路径完整可用。"}],
    },
}

STAGE0_CONTENT = {"literature": LITERATURE_STAGE0, "music": MUSIC_STAGE0, "english": ENGLISH_STAGE0}
for _pack in STAGE0_CONTENT.values():
    _unit_ids = list((_pack.get("units") or {}).keys())
    for _index, _unit_id in enumerate(_unit_ids):
        _pack["units"][_unit_id]["prerequisites"] = _unit_ids[:_index]
    (_pack.get("exam") or {})["prerequisites"] = _unit_ids


def get_stage0_lesson(course: str, unit_id: str) -> dict[str, Any] | None:
    """返回课程 Stage 0 单元内容的深拷贝，防止调用者改写内置素材。"""
    cid = str(course or "").strip().lower()
    uid = str(unit_id or "").strip()
    book = STAGE0_CONTENT.get(cid)
    if not isinstance(book, dict):
        return None
    row = book.get("exam") if uid == "0.exam" else (book.get("units") or {}).get(uid)
    return deepcopy(row) if isinstance(row, dict) else None


def validate_stage0_content() -> list[str]:
    """检查三科 Stage 0 的闭环字段、稳定 ID 和独立素材家族。"""
    errors: list[str] = []
    expected = {"literature": {"0.1", "0.2", "0.3", "0.4"}, "music": {"0.1", "0.2", "0.3", "0.4"}, "english": {"0.1", "0.2", "0.3", "0.4"}}
    for course, data in STAGE0_CONTENT.items():
        units = data.get("units") or {}
        if set(units) != expected.get(course):
            errors.append(f"{course} 单元集合应为 0.1–0.4")
        rows = list(units.items()) + [("0.exam", data.get("exam") or {})]
        ids: set[str] = set()
        for uid, row in rows:
            if row.get("unit_id") != uid:
                errors.append(f"{course}/{uid} 单元 ID 不一致")
            if not isinstance(row.get("prerequisites"), list):
                errors.append(f"{course}/{uid} 前置单元格式错误")
            if not str(row.get("objective") or row.get("title") or "").strip():
                errors.append(f"{course}/{uid} 缺少目标")
            if uid != "0.exam":
                for field in ("skill_ids", "demo", "guided_practice", "independent_tasks", "delayed_retests", "daily_collection", "practice", "sources"):
                    if not row.get(field):
                        errors.append(f"{course}/{uid} 缺少 {field}")
                for field in ("independent_tasks", "delayed_retests"):
                    tasks = row.get(field) or []
                    families = [str(t.get("material_family") or "") for t in tasks]
                    if len(tasks) < 2 or any(not family for family in families) or len(set(families)) != len(families):
                        errors.append(f"{course}/{uid} {field} 必须包含至少两个不同素材家族")
                    for task in tasks:
                        tid = str(task.get("id") or "")
                        if not tid or tid in ids:
                            errors.append(f"{course}/{uid} 存在空/重复任务 ID：{tid}")
                        ids.add(tid)
            else:
                for field in ("skill_ids", "independent_tasks", "delayed_retests", "sources"):
                    if not row.get(field):
                        errors.append(f"{course}/0.exam 缺少 {field}")
                families = [str(t.get("material_family") or "") for t in row.get("independent_tasks") or []]
                if len(families) < 2 or len(set(families)) != len(families):
                    errors.append(f"{course}/0.exam 独立任务素材家族不足或重复")
    return errors
