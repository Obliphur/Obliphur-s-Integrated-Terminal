package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDateTime

/** 词条: id, 组 (同一组互相冲突, 界面上排在同一列), 等级, 名字, 描述, 另外冲突的词条. */
/** 未知变量用的随机数: roll() 是 [0, 1) 的小数, pick(n) 是 [0, n) 的下标 (测试时可以换成固定的). */
class Dice(val roll: () -> Double = { kotlin.random.Random.nextDouble() },
           val pick: (Int) -> Int = { kotlin.random.Random.nextInt(it) })

/** 黑雾 (18.3): 一天 48 个半小时各一句假内容. 只存编号, 显示时对词池长度取余 (中英文共用).
 *  FOG_POOL: 动词 / 量词 / 名词词池的大小 (同 LogStatsScreens.kt 的词池); 一次抽的 48 句里每类词都不重复. */
const val FOG_SLOTS = 48
val FOG_POOL = intArrayOf(125, 80, 150)

fun fogWordsJson(r: java.util.Random): JSONArray {
    val cols = FOG_POOL.map { n -> (0 until n).shuffled(r).take(FOG_SLOTS) }
    return JSONArray((0 until FOG_SLOTS).map { i -> JSONArray(cols.map { it[i] }) })
}

class Term(val id: String, val group: String, val level: Int, val name: String, val desc: String,
           val conflicts: List<String> = emptyList())

/** 统计页的合约记录的一行 (和合约页一样): 等级, 要显示的词条 id, 是否失效, 降级前的原词条 id 或 "". */
data class RecRow(val level: Int, val id: String, val void: Boolean, val orig: String)

/** 词条组合 (MECHANICS 18.3.1): 列出的词条 / 词条系列 (任意一档都算) 同时选着时生效.
 *  level: 额外的危机等级; rest: 休息时间的额外乘区; gift: 开始时给的休息时间 (秒); end: 完成时给的休息时间 (秒).
 *  成员因违反失效 (降级不算失效) 时组合不再生效: 危机等级 / 乘区 / 结束后收益都没了, 开始时给的不收回. */
class Combo(val id: String, val name: String, val color: String, val reqs: List<String>,
            val level: Int, val rest: Double, val gift: Int, val end: Int, val desc: String)

/**
 * 合约 (MECHANICS 18). 对应桌面版 contract.py.
 * 存档 contract.json: 进行中的合约 (live), 结束了的合约 (history, 整点记录的锁定也看它), 没开始的草稿 (draft).
 * live 和 history 随设备同步, draft 只留在本机.
 */
class Contract(private val file: File) {
    companion object {
        const val BASE_SECONDS = 3 * 3600.0
        const val IDLE_LIMIT = 15 * 60.0
        /** 合约中有绑定的设备离线累计超过这么久就失败 (不要求连续). */
        const val OFFLINE_LIMIT = IDLE_LIMIT      // 和空闲共用这 15 分钟 (重叠的部分只算一次)
        /** 初始目标生命值: 每违反一次减一, 减到 0 合约失败. */
        const val VIOLATION_LIMIT = 4
        const val HISTORY_KEEP = 30
        const val HARD_LEVEL = 20

        // 成系列的 (有好几档的) 在前, 界面上放在左边, 一组一列; 同一模块的系列挨在一起.
        // 零散的 (只有一档的) 在后, 放在右边, 按等级排成行; 同一模块的上下对齐.
        val TERMS = listOf(
            // ==== 第 1 页 ====
            Term("long1", "long", 1, "环境:持久战-I", "时长改为120%, 结算休息时长×110%"),
            Term("long2", "long", 2, "环境:持久战-II", "时长改为140%, 结算休息时长×120%"),
            Term("long3", "long", 3, "环境:持久战-III", "时长改为160%, 结算休息时长×130%"),
            Term("retreat1", "retreat", 1, "环境:退路封锁-I", "初始目标生命值为3"),
            Term("retreat2", "retreat", 2, "环境:退路封锁-II", "初始目标生命值为2"),
            Term("last", "retreat", 3, "最后防线", "初始目标生命值为1"),
            Term("deep1", "deep", 1, "目标:纵深推进-I", "专注的时间不能少于40min"),
            Term("deep2", "deep", 2, "目标:纵深推进-II", "专注的时间不能少于80min"),
            Term("chan1", "chan", 1, "环境:通道阻塞-I", "在专注期间的最大窗口数改为5"),
            Term("chan2", "chan", 2, "环境:通道阻塞-II", "在专注期间的最大窗口数改为4"),
            Term("tired1", "tired", 1, "环境:疲惫-I", "基础休息倍率由80%改为70%"),
            Term("tired2", "tired", 2, "环境:疲惫-II", "基础休息倍率由80%改为60%"),
            Term("tired3", "tired", 3, "环境:疲惫-III", "基础休息倍率由80%改为50%"),
            Term("short1", "short", 1, "环境:支援短缺-I", "可用的合约开始前已保存休息时间改为50%"),
            Term("short2", "short", 2, "环境:支援短缺-II", "不能使用合约开始前已经保存的休息时间"),
            Term("hoard", "hoard", 1, "禁止囤囤鼠!", "不能提前结束休息 但是获得的休息时间改为110%",
                listOf("short1", "short2")),
            Term("seal", "seal", 1, "环境:记录封锁", "无法修改已经被填写的格子 (包括自动填写和手动填写); 每次完成填写时, 另外随机封锁两个可以封锁的格子"),
            Term("fine", "fine", 2, "目标:细化规范", "记录变为30min一次"),
            // ==== 第 2 页 ====
            Term("info1", "info", 1, "环境:信息阻断-I", "可用的剩余联网时间改为80% 且不能使用借贷"),
            Term("info2", "info", 2, "环境:信息阻断-II", "可用的剩余联网时间改为65% 且不能使用借贷"),
            Term("info3", "info", 3, "环境:信息阻断-III", "可用的剩余联网时间改为50% 且不能使用借贷"),
            Term("erode1", "erode", 1, "环境:侵蚀-I", "网络申请冷却期改为200%"),
            Term("erode2", "erode", 2, "环境:侵蚀-II", "网络申请冷却期改为300%"),
            Term("suppress", "suppress", 1, "环境:抑制", "不能使用快速访问功能"),
            Term("jam", "jam", 2, "环境:全频道阻塞干扰", "期间使用proxy block-all模式"),
            Term("quiet", "quiet", 1, "环境:静默协议", "专注中不能处于联网状态"),
            Term("music", "music", 1, "环境:乐理之灾", "合约期间音乐播放软件禁止联网 可以通过点击解除网络禁令"),
            Term("silent", "silent", 2, "环境:无言为真", "合约期间社交软件和与AI聊天的软件禁止联网 可以通过点击解除网络禁令"),
            Term("game", "game", 1, "环境:禁游令", "合约期间游戏和游戏平台禁止联网 可以通过点击解除网络禁令"),
            Term("video", "video", 1, "环境:低帧的诅咒", "合约期间视频平台禁止联网 可以通过点击解除网络禁令"),
            Term("gaze", "gaze", 1, "目光", "合约期间用电脑或手机的摄像头记录使用者的行为 结束后保存录像"),
            Term("scar", "scar", 1, "刻痕", "合约期间录制整个屏幕 结束后保存录像"),
            Term("move", "move", 1, "目标:高机动", "现实中的移动速度+50%"),
            Term("confine", "confine", 1, "目标:禁足", "在非休息时间不能离开工作岗位进行活动"),
            Term("fog", "fog", 1, "环境:黑雾", "合约期间 专注时长 合约的剩余时间 成就 日历 统计数据不可见 且无法打开设置"),
            Term("unknown", "unknown", 3, "未知变量", "合约开始时 以及之后每过一个整小时 从当前可以选择的1-2级词条中随机启用一个或随机施加效果\n选中的词条不算进危机等级"),
        )
        val BY_ID = TERMS.associateBy { it.id }
        val GROUPS = TERMS.map { it.group }.distinct()
        /** 前置条件: 选了后面的词条才能选这个 (MECHANICS 18.3); 去掉前置的词条时它也一起去掉. 合约中前置失效了不影响. */
        val NEEDS = mapOf("move" to "gaze", "confine" to "gaze")
        /** 词条板: 每一列从上往下按等级, 同一类的放在一列, 相似的挨着; 两页各 18 个词条. 同 contract.py 的 BOARD. */
        val BOARD = listOf(
            // 第 1 页 (0-9): 合约, 专注, 休息, 整点记录, 联网 (额度 / 冷静期)
            listOf("long1", "long2", "long3"), listOf("retreat1", "retreat2", "last"), listOf("deep1", "deep2"),
            listOf("chan1", "chan2"), listOf("tired1", "tired2", "tired3"), listOf("short1", "short2"),
            listOf("hoard"), listOf("seal", "fine"),
            listOf("info1", "info2", "info3"), listOf("erode1", "erode2"),
            // 第 2 页 (10-19): 联网 (快速访问 / 静默), 网络禁令, 录像, 现实, 黑雾 / 未知变量
            listOf("suppress", "jam"), listOf("quiet"), listOf("music", "silent"), listOf("game"), listOf("video"),
            listOf("gaze"), listOf("scar"), listOf("move"), listOf("confine"), listOf("fog", "unknown"),
        )
        const val PAGE_SPLIT = 10                // 第 1 页的列数 (两页各 10 列, 均匀分布)
        /** 词条 → 列. */
        val LAYOUT: Map<String, Int> = BOARD.withIndex().flatMap { (i, col) -> col.map { it to i } }.toMap()
        val BOARD_COLS = BOARD.size
        val MAX_LEVEL = TERMS.maxOf { it.level }
        /** 词条板翻页: 词条两页 (每页的列), 第 3 页 (COMBO_PAGE) 是词条组合 (只写名字和要哪些词条). */
        val PAGES = listOf(0 until PAGE_SPLIT, PAGE_SPLIT until BOARD_COLS)
        const val COMBO_PAGE = 2
        private val ORDER = TERMS.mapIndexed { i, t -> t.id to i }.toMap()

        // 软规则: 界面上照样能做, 但会被算作违反, 这个词条降一级 (结算按降级后的等级);
        // 其余是硬规则, 立即生效 (记录封锁, 细化规范, 持久战, 疲惫).
        // 录像 (目光 / 刻痕) 违反一次就失效 (录像停止): 不在 LOWER / SINGLE 里.
        val SOFT = setOf("info1", "info2", "info3", "chan1", "chan2", "music", "suppress", "short1", "short2",
            "silent", "game", "video", "gaze", "scar", "deep1", "deep2", "quiet", "hoard", "unknown", "fog", "jam")
        /** 降一级换成哪个词条. */
        val LOWER = mapOf("info3" to "info2", "info2" to "info1", "chan2" to "chan1",
            "short2" to "short1", "deep2" to "deep1")
        /** 只有一档的软规则: 降级时等级减一, 减到 0 就失效. */
        val SINGLE = setOf("music", "suppress", "silent", "game", "video", "quiet", "hoard", "jam")

        val DURATION = mapOf("long1" to 1.2, "long2" to 1.4, "long3" to 1.6)
        val NET_SHARE = mapOf("info1" to 0.8, "info2" to 0.65, "info3" to 0.5)
        /** 合约中专注换来的休息时间的基础倍率; 有疲惫时换成疲惫的倍率. */
        const val BASE_REST = 0.8
        val REST = mapOf("tired1" to 0.7, "tired2" to 0.6, "tired3" to 0.5)
        /** 休息时间额外的乘区 (和疲惫相乘): 禁止囤囤鼠! ×1.1, 打年糕 ×1.2 (词条组合). */
        val REST_BONUS = mapOf("hoard" to 1.1)
        /** 持久战: 完成合约的结算休息时长 ×110 / 120 / 130%. */
        val LONG_REWARD = mapOf("long1" to 1.1, "long2" to 1.2, "long3" to 1.3)
        /** 合约中专注换来的休息时间乘多少: 基础 ×0.8, 有疲惫时换成疲惫的 (取最低的); 再乘额外的乘区 / 组合的乘区. */
        fun restFactorOf(terms: Collection<String>): Double =
            (terms.mapNotNull { REST[it] }.minOrNull() ?: BASE_REST) * terms.fold(1.0) { f, t -> f * (REST_BONUS[t] ?: 1.0) } * comboRest(terms)
        /** 录像的词条 → 录什么. */
        val RECORD = mapOf("gaze" to "camera", "scar" to "screen")
        /** 禁止打开某类应用的词条 (每秒看前台应用). */
        val BANS = listOf("music", "silent", "game", "video")
        val WINDOWS = mapOf("chan1" to 5, "chan2" to 4)
        /** 支援短缺: 合约开始前积攒的休息时间能用几成. */
        val SUPPLY = mapOf("short1" to 0.5, "short2" to 0.0)
        /** 整点记录的词条: 整点记录关着时, 这次合约中照样开启. */
        val HOUR_TERMS = setOf("seal", "fine")
        /** 初始目标生命值 (硬规则). */
        val LIFE = mapOf("retreat1" to 3, "retreat2" to 2, "last" to 1)

        // 词条组合 (MECHANICS 18.3.1): 列出的词条 / 词条系列 (任意一档都算) 同时选着时生效, 效果栏的第 3 页列出它们.
        val COMBOS = listOf(
            Combo("mochi", "打年糕", "yellow", listOf("tired", "long", "fine", "deep"), 1, 1.2, 0, 0,
                "额外 1 危机等级\n休息时间 ×120%"),
            Combo("nofun", "互联网娱乐的败退", "purple", listOf("music", "silent", "game", "video"), 0, 1.0, 20 * 60, 0,
                "合约开始时 休息 +20 分钟"),
            Combo("flawless", "无懈可击", "blue", listOf("last", "unknown", "move", "confine", "gaze", "scar"), 0, 1.0, 20 * 60, 0,
                "合约开始时 休息 +20 分钟"),
            Combo("isolation", "信息隔绝", "red", listOf("info", "chan", "erode", "suppress", "fog", "quiet", "jam"), 1, 1.0, 0, 10 * 60,
                "额外 1 危机等级\n完成合约时 休息 +10 分钟"),
        )
        val COMBOS_BY_ID = COMBOS.associateBy { it.id }

        // 合约主题 (MECHANICS 18.7): 起源 / 都市之意. 开始合约时用的主题记在合约里 (随同步), 完成合约时按它结算:
        // 起源 + 无懈可击 凑齐着, 结算休息时间额外 +5 分钟 (和组合自己的"完成时给的"一样先加上, 再乘持久战); 都市之意没有加成.
        // "" = 没有主题 (开始时没记, 例如旧版本开始的合约 / 选了"跟随界面主题"): 没有这一项加成. 同 contract.py.
        val THEMES = mapOf("ops" to "起源", "urban" to "都市之意")
        const val DEFAULT_THEME = "ops"
        val THEME_COMBO = mapOf("ops" to "flawless")      // 主题 -> 绑定的组合 (没有的主题没有加成)
        const val THEME_END = 5 * 60

        /** 设置里的合约页主题 (ops / urban / ui) → 记进合约的主题 (ui 和不认识的 = ""). */
        fun cleanTheme(theme: String?): String = if (theme != null && theme in THEMES) theme else ""
        /** 主题加成: 主题绑定的组合凑齐着时, 完成合约额外给的休息时间 (秒). */
        fun themeEnd(terms: Collection<String>, theme: String = ""): Int {
            val id = THEME_COMBO[cleanTheme(theme)] ?: return 0
            return if (comboDone(COMBOS_BY_ID[id]!!, terms)) THEME_END else 0
        }
        /** 组合栏里这个组合的主题加成说明 (这个组合不是主题绑定的就是 ""). */
        fun themeNote(combo: Combo, theme: String = ""): String {
            val t = cleanTheme(theme)
            return if (t.isNotEmpty() && THEME_COMBO[t] == combo.id) "${THEMES[t]}: 完成合约时 休息额外 +${THEME_END / 60} 分钟" else ""
        }
        val COMBO_COLORS = mapOf("yellow" to "#ffd23f", "purple" to "#b06cf0", "blue" to "#2456c7", "red" to "#ff2b3a")
        /** 组合的要求在界面上怎么写: 成系列的一组只写一个名字. */
        val GROUP_NAMES = mapOf("long" to "持久战", "tired" to "疲惫", "info" to "信息阻断",
            "chan" to "通道阻塞", "erode" to "侵蚀", "deep" to "纵深推进")

        fun reqName(req: String): String =
            GROUP_NAMES[req] ?: (BY_ID[req]?.name ?: req).substringAfter(':').substringBefore('-')

        /** 这个词条组合凑齐了没有: 每一条要求都有一个选着的词条 (系列的任意一档都算). */
        fun comboDone(combo: Combo, terms: Collection<String>): Boolean {
            val t = terms.filter { it in BY_ID }
            return combo.reqs.all { req -> t.any { id -> if (req in GROUPS) BY_ID[id]!!.group == req else id == req } }
        }

        /** 组合的状态: done 凑齐了 / void 开始时凑齐过, 有成员失效了 / open 还没凑齐. */
        fun comboState(combo: Combo, terms: Collection<String>, orig: Collection<String>? = null): String = when {
            comboDone(combo, terms) -> "done"
            orig != null && comboDone(combo, orig) -> "void"
            else -> "open"
        }

        /** 凑齐的组合带来的额外危机等级. */
        fun comboLevel(terms: Collection<String>): Int = COMBOS.filter { comboDone(it, terms) }.sumOf { it.level }
        /** 凑齐的组合带来的休息时间乘区. */
        fun comboRest(terms: Collection<String>): Double = COMBOS.filter { comboDone(it, terms) }.fold(1.0) { f, c -> f * c.rest }
        /** 合约开始时凑齐的组合给的休息时间 (秒, 算合约中得到的). */
        fun comboGift(terms: Collection<String>): Int = COMBOS.filter { comboDone(it, terms) }.sumOf { it.gift }
        /** 完成合约时凑齐的组合额外给的休息时间 (秒), 加上主题加成 (themeEnd). */
        fun comboEnd(terms: Collection<String>, theme: String = ""): Int =
            COMBOS.filter { comboDone(it, terms) }.sumOf { it.end } + themeEnd(terms, theme)

        /** 凑齐了的组合的成员词条 → 颜色 (界面上用这个颜色框住它们). 没凑齐的不算. */
        fun comboMarks(terms: Collection<String>): Map<String, String> {
            val out = LinkedHashMap<String, String>()
            for (c in COMBOS) {
                if (!comboDone(c, terms)) continue
                for (t in terms) {
                    if (t !in BY_ID) continue
                    val hit = c.reqs.any { req -> if (req in GROUPS) BY_ID[t]!!.group == req else t == req }
                    if (hit && t !in out) out[t] = COMBO_COLORS[c.color]!!
                }
            }
            return out
        }

        /** 选了这些词条时的初始目标生命值. */
        fun lifeOf(terms: Collection<String>): Int = terms.mapNotNull { LIFE[it] }.minOrNull() ?: VIOLATION_LIMIT
        /** 支援短缺: 还差这么多秒就用超时各提醒一次. */
        val SUPPLY_WARN = listOf(180, 60)
        /** 纵深推进: 一段专注至少这么多秒, 不到就结束算违反. */
        val DEEP = mapOf("deep1" to 40 * 60, "deep2" to 80 * 60)
        /** 黑雾 (软): 合约中切到计时器以外的页面满这么多次算一次违反, 每个钟点清零. */
        const val FOG_SWITCHES = 50
        /** 全频道阻塞干扰 (软): 打开的程序 / 应用被名单禁止满这么多次算一次违反, 每个钟点清零. */
        const val JAM_BLOCKS = 20
        /** 记录封锁: 每次完成填写时另外随机封锁几个格子. */
        const val SEAL_EXTRA = 2
        /** 侵蚀: 网络申请的冷静期乘多少 (硬规则). */
        val COOLDOWN_X = mapOf("erode1" to 2.0, "erode2" to 3.0)
        /** 未知变量: 合约的每个小时开始时随机抽一个 1-2 级的词条; 不会选中录像和持久战的词条.
         *  抽中的词条 3 分钟后生效, 只在抽中的那个小时里有效, 这个小时结束时移除 (不算违反); 同时只有一个.
         *  退路封锁只在目标生命值减少后不为 0 时才选. */
        const val RANDOM = "unknown"
        val RANDOM_LEVELS = 1..2
        val RANDOM_SKIP = setOf("gaze", "scar", "long1", "long2")
        /** 抽中后过这么多分钟才生效. */
        const val RANDOM_DELAY_MIN = 3L
        /** 未知变量的每次判定: 有能选的词条时 75% 抽词条, 25% 施加效果; 没有能选的词条时一定是效果.
         *  不选已经选过的词条; 通过违反失效的词条 (开始时选的, 或者未知变量选中的) 可以再回到词条池, 但只会再被选中一次. */
        const val RANDOM_TERM_P = 0.75
        val RANDOM_EFFECTS = listOf("rest_cut" to 15, "lock" to 15, "rest_add" to 15, "double" to 15, "slow" to 10, "none" to 30)
        /** 休息时间 -10 / +10 分钟 (正在休息时改这次休息, 否则改积攒的). */
        const val RANDOM_REST = 10 * 60
        /** 阻滞: 下一次专注的时间按 90% 增长. */
        const val RANDOM_SLOW = 0.9
        /** 一个小时里最多判定这么多次 ("再判定两次"连着抽到时). */
        const val RANDOM_ROLLS = 9

        /** 一次判定的效果: 按 RANDOM_EFFECTS 的权重. */
        fun effect(dice: Dice): String {
            var r = dice.roll() * RANDOM_EFFECTS.sumOf { it.second }
            for ((eff, w) in RANDOM_EFFECTS) {
                if (r < w) return eff
                r -= w
            }
            return RANDOM_EFFECTS.last().first
        }
        /** 被违反到失效的词条 (降到最低一档后又违反了) 照样检查: 再次触发只响警报, 不扣目标生命值;
         *  每个词条这么多秒最多响一次. */
        const val ECHO_COOLDOWN = 120L

        /** 总等级 → 完成合约时给的休息时间 (分钟, 固定; 按结束时的等级). */
        // 0 级 20 分钟, 30 级起封顶 45 分钟; 中间每一级按直线均匀填充, 四舍五入到整分钟
        private const val REST_MIN = 20
        private const val REST_MAX = 45
        private const val REST_TOP = 30

        /** 乐理之灾: 常见的音乐播放应用 (包名). 视频播放器 (VLC, MX Player …) 不算. */
        val MUSIC_APPS = setOf(
            "com.netease.cloudmusic", "com.tencent.qqmusic", "com.kugou.android", "com.kugou.android.lite",
            "cn.kuwo.player", "cn.kuwo.kwmusichd", "com.spotify.music", "com.apple.android.music",
            "com.google.android.apps.youtube.music", "com.miui.player", "com.android.music",
            "com.sec.android.app.music", "com.huawei.music", "com.hihonor.cloudmusic", "com.android.mediacenter",
            "com.oppo.music", "com.heytap.music", "com.android.bbkmusic", "com.meizu.media.music",
            "com.tencent.blackkey", "cmccwm.mobilemusic", "com.luna.music", "com.ximalaya.ting.android",
            "com.soundcloud.android", "com.aspiro.tidal", "deezer.android.app", "com.amazon.mp3",
            "in.krosbits.musicolet", "com.maxmpz.audioplayer", "com.poweramp.v3",
            "com.foobar2000.foobar2000", "com.salt.music", "com.kanjian.music",
        )

        /** 无言为真: 常见的社交应用和与 AI 聊天的应用 (包名). */
        val SOCIAL_APPS = setOf(
            "com.tencent.mm", "com.tencent.mobileqq", "com.tencent.tim", "com.tencent.qqlite", "com.sina.weibo",
            "com.sina.weibolite", "com.zhihu.android", "com.xingin.xhs", "com.baidu.tieba", "com.douban.frodo",
            "org.telegram.messenger", "org.telegram.messenger.web", "com.discord", "com.whatsapp",
            "com.facebook.katana", "com.facebook.orca", "com.facebook.lite", "com.instagram.android",
            "com.twitter.android", "com.reddit.frontpage", "jp.naver.line.android", "com.skype.raider",
            "org.thoughtcrime.securesms", "com.kakao.talk", "com.instagram.barcelona", "com.soul.android",
            "com.openai.chatgpt", "com.anthropic.claude", "com.deepseek.chat", "com.larus.nova",
            "com.moonshot.kimichat", "com.tencent.hunyuan.app.chat", "com.aliyun.tongyi", "com.baidu.newapp",
            "com.google.android.apps.bard", "com.microsoft.copilot", "ai.perplexity.app.android", "com.poe.android",
            "ai.x.grok", "com.quark.browser.ai",
        )

        /** 禁游令: 常见的游戏和游戏平台 (包名). */
        val GAME_APPS = setOf(
            "com.tencent.tmgp.sgame", "com.tencent.tmgp.pubgmhd", "com.tencent.lolm", "com.tencent.jkchess",
            "com.tencent.tmgp.cf", "com.tencent.tmgp.speedmobile", "com.tencent.letsgo", "com.tencent.mf.uam",
            "com.tencent.tmgp.dnf", "com.tencent.af", "com.tencent.ig", "com.miHoYo.Yuanshen", "com.miHoYo.hkrpg",
            "com.miHoYo.Nap", "com.miHoYo.bh3", "com.miHoYo.GenshinImpact", "com.HoYoverse.hkrpgoversea",
            "com.HoYoverse.Nap", "com.kurogame.mingchao", "com.hypergryph.arknights", "com.bilibili.fatego",
            "com.netease.onmyoji", "com.netease.party", "com.netease.mc", "com.netease.hyxd", "com.netease.sky",
            "com.netease.dwrg", "com.netease.l22", "com.mojang.minecraftpe", "com.roblox.client",
            "com.supercell.clashofclans", "com.supercell.clashroyale", "com.supercell.brawlstars",
            "com.activision.callofduty.shooter", "com.dts.freefireth", "com.innersloth.spacemafia",
            "com.papegames.infinitynikki", "com.papegames.lysk", "com.lilithgame.roc.gp", "com.taptap",
            "com.taptap.global", "com.valvesoftware.android.steam.community", "com.huawei.gamebox",
            "com.xiaomi.gamecenter", "com.vivo.game", "com.nearme.gamecenter", "com.hihonor.gamecenter",
            "com.netease.gl", "com.yostar.aethergazer", "com.tencent.nrc", "com.gameloft.android.ANMP.GloftA9HM",
        )

        /** 低帧的诅咒: 常见的视频平台 (包名). 本地的视频播放器 (VLC, MX Player …) 不算. */
        val VIDEO_APPS = setOf(
            "tv.danmaku.bili", "com.bilibili.app.in", "tv.danmaku.bilibilihd", "com.bilibili.app.blue",
            "com.google.android.youtube", "app.revanced.android.youtube", "com.youku.phone", "com.tencent.qqlive",
            "com.qiyi.video", "com.qiyi.video.lite", "com.hunantv.imgo.activity", "com.ss.android.article.video",
            "com.ss.android.ugc.aweme", "com.ss.android.ugc.aweme.lite", "com.ss.android.ugc.live",
            "com.smile.gifmaker", "com.kuaishou.nebula", "com.zhiliaoapp.musically", "com.ss.android.ugc.trill",
            "air.tv.douyu.android", "com.duowan.kiwi", "tv.twitch.android.app", "com.netflix.mediaclient",
            "tv.acfundanmaku.video", "com.baidu.haokan", "com.tencent.weishi", "com.mgtv.tv",
        )

        /** 网络禁令也封锁这一类的网站 (MECHANICS 18.3): 域名本身和它的子域名; 优先级最高, 联网申请也解除不了. 同 contract.py 的 BAN_DOMAINS. */
        val BAN_DOMAINS: Map<String, Set<String>> = mapOf(
            "music" to setOf(
                "music.163.com", "y.qq.com", "kugou.com", "kuwo.cn", "music.migu.cn", "qianqian.com", "ximalaya.com",
                "spotify.com", "music.apple.com", "music.youtube.com", "soundcloud.com", "deezer.com", "tidal.com",
                "music.amazon.com", "pandora.com",
            ),
            "silent" to setOf(
                "weibo.com", "weibo.cn", "zhihu.com", "xiaohongshu.com", "tieba.baidu.com", "douban.com",
                "qzone.qq.com", "wx.qq.com", "web.wechat.com", "twitter.com", "x.com", "facebook.com",
                "instagram.com", "threads.net", "reddit.com", "discord.com", "telegram.org", "t.me",
                "web.whatsapp.com", "line.me", "chatgpt.com", "chat.openai.com", "claude.ai", "chat.deepseek.com",
                "gemini.google.com", "kimi.moonshot.cn", "kimi.com", "doubao.com", "yuanbao.tencent.com",
                "tongyi.aliyun.com", "tongyi.com", "yiyan.baidu.com", "copilot.microsoft.com", "poe.com",
                "perplexity.ai", "grok.com", "character.ai",
            ),
            "game" to setOf(
                "steampowered.com", "steamcommunity.com", "epicgames.com", "wegame.com.cn", "ea.com", "battle.net",
                "blizzard.com", "ubisoft.com", "gog.com", "riotgames.com", "leagueoflegends.com", "mihoyo.com",
                "hoyoverse.com", "taptap.cn", "taptap.io", "4399.com", "7k7k.com", "roblox.com", "minecraft.net",
                "poki.com", "crazygames.com", "itch.io", "xbox.com", "playstation.com",
            ),
            "video" to setOf(
                "bilibili.com", "b23.tv", "youtube.com", "youtu.be", "youku.com", "v.qq.com", "iqiyi.com",
                "mgtv.com", "ixigua.com", "douyin.com", "kuaishou.com", "tiktok.com", "douyu.com", "huya.com",
                "twitch.tv", "netflix.com", "acfun.cn", "nicovideo.jp", "haokan.baidu.com", "weishi.qq.com",
                "channels.weixin.qq.com",
            ),
        )

        /** 一类应用 (BANS 之一) 的包名. */
        fun banApps(kind: String): Set<String> = when (kind) {
            "music" -> MUSIC_APPS
            "silent" -> SOCIAL_APPS
            "game" -> GAME_APPS
            "video" -> VIDEO_APPS
            else -> emptySet()
        }

        fun levelOf(terms: Collection<String>) =
            terms.sumOf { BY_ID[it]?.level ?: 0 } + comboLevel(terms)

        /** 危机等级的写法: 扣过等级时写成 最终等级[最初等级-扣的等级], 例如 9[12-3]; 没扣过只写最终等级. */
        fun levelLabel(level: Int, orig: Int): String = if (orig > level) "$level[$orig-${orig - level}]" else "$level"
        fun restMinutes(level: Int): Int {
            val lv = level.coerceIn(0, REST_TOP)
            return REST_MIN + (2 * (REST_MAX - REST_MIN) * lv + REST_TOP) / (2 * REST_TOP)   // 四舍五入 (.5 进位)
        }
        /** 完成合约时存进积攒的休息时间的秒数 (按等级查表 + 凑齐的组合的结束后收益 + 主题加成, 再乘持久战的倍率). */
        fun restReward(level: Int, terms: Collection<String> = emptyList(), theme: String = ""): Int =
            Math.round((restMinutes(level) * 60 + comboEnd(terms, theme)) * (terms.firstNotNullOfOrNull { LONG_REWARD[it] } ?: 1.0)).toInt()
        /** 第 n 次 (n >= 1) "还在吗"提醒在开始专注后多少秒 (MECHANICS 6.6).
         *  普通专注: 每 every 秒一次; 合约专注: 每次间隔 40 ~ 60 分钟里随机的整分钟,
         *  按开始专注的时刻 (精确到秒) 和第几次用 FNV-1a 算, 同 contract.py 的 check_mark (电脑和手机一样). */
        fun checkMark(n: Int, start: LocalDateTime?, contract: Boolean, every: Double): Double {
            if (!contract || start == null) return every * n
            val key = start.format(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss"))
            return (1..n).sumOf { i -> 60.0 * (40 + fnv("$key/$i") % 21) }
        }

        private fun fnv(text: String): Long {
            var h = 0x811C9DC5L
            for (b in text.toByteArray(Charsets.UTF_8)) h = ((h xor (b.toLong() and 0xFF)) * 0x01000193L) and 0xFFFFFFFFL
            return h
        }

        /** 合约结束时给出完成奖励的几成: k = 进行了多久 / 总时长.
         *  k <= 0.3: 0; 0.3 < k < 1: 0.6 * ((k - 0.3) / 0.7)² (f'' > 0, k → 1 时趋近 0.6); k = 1: 1. 同 contract.py. */
        fun restShare(k: Double): Double {
            val x = k.coerceIn(0.0, 1.0)
            if (x >= 1.0) return 1.0
            if (x <= 0.3) return 0.0
            val t = (x - 0.3) / 0.7
            return 0.6 * t * t
        }
        /** 完成合约时休息时间一共多少分钟 (界面上写 "完成后休息 +N 分钟"). */
        fun restMinutesTotal(level: Int, terms: Collection<String> = emptyList(), theme: String = ""): Int =
            restReward(level, terms, theme) / 60
        /** 合约开始时存进积攒的休息时间的秒数 (凑齐的组合给的, 算合约中得到的). */
        fun restGift(terms: Collection<String>): Int = comboGift(terms)

        fun durationOf(terms: Collection<String>): Double =
            BASE_SECONDS * (terms.mapNotNull { DURATION[it] }.maxOrNull() ?: 1.0)

        fun conflicts(a: String, b: String): Boolean {
            if (a == b) return false
            val ta = BY_ID[a] ?: return false
            val tb = BY_ID[b] ?: return false
            return ta.group == tb.group || b in ta.conflicts || a in tb.conflicts
        }

        /** 选了 selected 之后, id 和其中哪一个冲突 (没有冲突返回 null). */
        fun blockedBy(id: String, selected: Collection<String>): String? =
            selected.firstOrNull { it != id && conflicts(id, it) }

        /** id 的前置条件 (NEEDS) 没有选着时返回它, 否则 null. */
        fun needsOf(id: String, selected: Collection<String>): String? =
            NEEDS[id]?.takeIf { it !in selected }

        /** 去掉不认识的和互相冲突的 (后面的让位给前面的), 按 TERMS 的顺序.
         *  prereq: 也去掉前置条件没选的 (选词条 / 开始合约时; 合约中前置失效了不去掉). */
        fun clean(terms: Collection<String>, prereq: Boolean = false): List<String> {
            var out = mutableListOf<String>()
            for (t in terms) if (t in BY_ID && t !in out && blockedBy(t, out) == null) out.add(t)
            if (prereq) out = out.filter { needsOf(it, out) == null }.toMutableList()
            return out.sortedBy { ORDER[it] }
        }

        /** 统计页用: 最近 n 个顺利完成的合约 (按结束时刻从新到旧). */
        fun recentCompleted(history: List<JSONObject>, n: Int = 5): List<JSONObject> =
            history.filter { it.optString("result") == "completed" && it.optString("end").isNotEmpty() }
                .sortedByDescending { it.optString("end") }
                .take(maxOf(0, n))

        /** 统计页看一个合约的词条: [(名字, 是不是失效了)], 按开始时的顺序; 降级的按降级后的名字. */
        fun termsOfRecord(rec: JSONObject): List<Pair<String, Boolean>> {
            val last = HashMap<String, String>()
            for (t in rec.optJSONArray("terms")?.strings() ?: emptyList()) {
                BY_ID[t]?.let { last[it.group] = t }
            }
            val out = mutableListOf<Pair<String, Boolean>>()
            for (t in rec.optJSONArray("orig")?.strings() ?: emptyList()) {
                val spec = BY_ID[t] ?: continue
                val ft = last[spec.group]
                out.add((BY_ID[ft ?: t]?.name ?: spec.name) to (ft == null))
            }
            return out
        }

        /** 统计页的合约记录: 和合约页一样地列出词条. (等级, 要显示的词条 id, 是否失效, 降级前的原词条 id 或 "").
         *  按开始时 (orig) 的顺序, 未知变量选中的放最后; 降级的显示降成的 + 原词条, 失效的显示原词条并标失效. */
        fun recordRows(rec: JSONObject): List<RecRow> {
            val rand = (rec.optJSONArray("rand")?.strings() ?: emptyList()).toSet()
            val mine = (rec.optJSONArray("terms")?.strings() ?: emptyList()).filter { it in BY_ID && it !in rand }
            val out = mutableListOf<RecRow>()
            for (t in rec.optJSONArray("orig")?.strings() ?: emptyList()) {
                val spec = BY_ID[t] ?: continue
                val now = mine.firstOrNull { it == t || BY_ID[it]?.group == spec.group } ?: ""
                when {
                    now.isEmpty() -> out.add(RecRow(spec.level, t, true, ""))
                    now != t -> out.add(RecRow(BY_ID[now]!!.level, now, false, t))
                    else -> out.add(RecRow(spec.level, t, false, ""))
                }
            }
            for (t in rec.optJSONArray("terms")?.strings() ?: emptyList()) {
                if (t in BY_ID && t in rand) out.add(RecRow(BY_ID[t]!!.level, t, false, ""))
            }
            // 完成时凑齐了、没有失效的组合: 成员放在一起置顶 (按组合的顺序), 其余照旧
            val marks = recordMarks(rec)
            val order = COMBOS.withIndex().associate { (i, c) -> c.id to i }
            val top = out.filter { it.id in marks && !it.void }.sortedBy { order[marks[it.id]] }
            return top + out.filter { it !in top }
        }

        /** 统计页的合约记录: 完成时凑齐了的组合 (没有失效的) 的成员词条 → 组合 id (界面上用组合的颜色写它们).
         *  按结束时的词条算, 未知变量选中的不算 (同合约中的组合). 同 contract.py 的 record_marks. */
        fun recordMarks(rec: JSONObject): Map<String, String> {
            val rand = (rec.optJSONArray("rand")?.strings() ?: emptyList()).toSet()
            val mine = (rec.optJSONArray("terms")?.strings() ?: emptyList()).filter { it in BY_ID && it !in rand }
            val out = LinkedHashMap<String, String>()
            for (c in COMBOS) {
                if (!comboDone(c, mine)) continue
                for (t in mine) {
                    val hit = c.reqs.any { req -> if (req in GROUPS) BY_ID[t]!!.group == req else t == req }
                    if (hit && t !in out) out[t] = c.id
                }
            }
            return out
        }

        /** 完成合约后的第一次休息: 暂停时的结转比例 1 - (1 - x) / 2. */
        fun firstBreakRate(x: Double): Double = 1.0 - (1.0 - x.coerceIn(0.0, 1.0)) / 2.0
    }

    @Volatile var live: JSONObject = JSONObject().put("state", "none")
        private set(value) {
            field = value
            activeContractId = if (value.optString("state") == "active") value.optString("id", "") else ""
        }
    @Volatile var activeContractId: String = ""
        private set
    val history = mutableListOf<JSONObject>()
    var draft: List<String> = emptyList()
        private set
    /** 重置中: 不写文件. */
    var blocked: () -> Boolean = { false }
    /** 时间重叠的两个合约只能留一个 (MECHANICS 15.5): 作废了的合约 id (随同步); 等用户选的冲突 (只在本机, first 是本机原来的). */
    val voided = mutableSetOf<String>()
    val conflicts = mutableListOf<Pair<JSONObject, JSONObject>>()

    init {
        val d = Store.readObj(file)
        if (d != null) {
            d.optJSONObject("live")?.let { if (it.optString("state") in setOf("active", "none")) live = it }
            activeContractId = if (live.optString("state") == "active") live.optString("id", "") else ""
            if (active) live.put("terms", JSONArray(clean(live.optJSONArray("terms")?.strings() ?: emptyList())))
            d.optJSONArray("history")?.objects()?.filter { it.has("start") }?.let { history.addAll(it) }
            draft = clean(d.optJSONArray("draft")?.strings() ?: emptyList())
            d.optJSONArray("void")?.strings()?.let { voided.addAll(it) }
            d.optJSONArray("conflicts")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val p = arr.optJSONArray(i) ?: continue
                    val a = p.optJSONObject(0) ?: continue
                    val b = p.optJSONObject(1) ?: continue
                    conflicts.add(a to b)
                }
            }
        }
    }

    fun save() {
        if (blocked()) return
        history.sortBy { it.optString("end") }
        while (history.size > HISTORY_KEEP) history.removeAt(0)
        Store.write(file, JSONObject().put("live", live).put("history", JSONArray(history)).put("draft", JSONArray(draft))
            .put("void", JSONArray(voided.sorted()))
            .put("conflicts", JSONArray(conflicts.map { JSONArray().put(it.first).put(it.second) })))
    }

    // ---- 进行中的合约 ----

    val active get() = live.optString("state") == "active"
    val terms: List<String> get() = if (active) live.optJSONArray("terms")?.strings() ?: emptyList() else emptyList()
    fun has(id: String) = id in terms
    /** 被违反到失效的词条 (失效前的最低一档; 不算未知变量选中的和录像). */
    val lost: List<String> get() = if (active) (live.optJSONArray("lost")?.strings() ?: emptyList()).filter { it in BY_ID } else emptyList()
    /** 这个词条要不要检查: 选着, 或者已经被违反到失效. */
    fun watching(id: String) = has(id) || id in lost
    /** 触发的是已经失效的词条: 只响警报, 不扣目标生命值. */
    fun echo(id: String) = id.isNotEmpty() && !has(id) && id in lost
    private val echoAt = HashMap<String, LocalDateTime>()
    /** 已失效的词条再次触发的警报: 每个词条 ECHO_COOLDOWN 秒最多响一次 (只记在本机). */
    fun echoDue(id: String, now: LocalDateTime = LocalDateTime.now()): Boolean {
        val last = echoAt[id]
        if (last != null && secondsBetween(last, now) < ECHO_COOLDOWN) return false
        echoAt[id] = now
        return true
    }
    /** 已经失效的词条里属于 table 的那个 (这一类现在没有选着的). */
    private fun lostOf(table: Map<String, *>): String =
        if (terms.any { it in table }) "" else lost.firstOrNull { it in table } ?: ""
    val startAt get() = if (active) parseIso(live.optString("start")) else null
    val endAt get() = if (active) parseIso(live.optString("end")) else null
    /** 只有一档的词条被降了几级. */
    private val cut: JSONObject get() = (if (active) live.optJSONObject("cut") else null) ?: JSONObject()
    fun termLevel(id: String) = (BY_ID[id]?.level ?: 0) - cut.optInt(id, 0)
    /** 未知变量随机启用的词条 (不算进危机等级; 可以点击关闭, 算一次违反). */
    val rand: List<String> get() = if (active) (live.optJSONArray("rand")?.strings() ?: emptyList()).filter { it in terms } else emptyList()
    /** 算进危机等级的词条 (开始时选的现在还在的, 降级后算现在的; 不算未知变量选中的). 词条组合只看这些. */
    val mine get() = rand.let { r -> terms.filter { it !in r } }
    val level get() = mine.let { m -> m.sumOf { termLevel(it) } + comboLevel(m) }
    /** 开始时选的词条 (降级前). */
    val orig: List<String> get() = if (active) clean(live.optJSONArray("orig")?.strings() ?: terms) else emptyList()
    val origLevel get() = levelOf(orig)
    val violations get() = if (active) live.optInt("violations", 0) else 0
    /** 初始目标生命值. */
    val violationLimit get() = lifeOf(terms)
    /** 目标生命值还剩多少 (每违反一次减一, 减到 0 合约失败). */
    val life get() = maxOf(0, violationLimit - violations)
    /** 合约中已经给出的休息时间 (秒, 已乘疲惫). */
    val rest get() = if (active) live.dbl("rest") else 0.0
    /** 开始合约时用的主题 (起源 ops / 都市之意 urban; 没记的 = ""). */
    val theme: String get() = if (active) cleanTheme(live.optString("theme", "")) else ""
    /** 完成时给的休息时间 (秒): 按现在的等级查表, 加上凑齐的组合的结束后收益和主题加成; 结算按降级后的等级. */
    val reward get() = if (active) restReward(level, mine, theme).toDouble() else 0.0
    val owner: String get() = live.optString("owner", "")
    val id: Long get() = live.optLong("id", 0)

    fun setDraft(terms: Collection<String>) {
        draft = clean(terms, prereq = true)
        save()
    }

    /** pre: 开始时积攒的休息时间 (秒). 合约中暂停休息时这部分不打折; 支援短缺限制它能用几成. theme: 合约主题 (THEMES). */
    fun start(terms: Collection<String>, owner: String, now: LocalDateTime = LocalDateTime.now(), pre: Double = 0.0,
              cam: String = "", theme: String = "", stash: Double = 0.0) {
        val t = clean(terms, prereq = true)
        val n = now.withNano(0)
        val p = maxOf(0.0, pre)
        val share = supplyShare(t)
        live = JSONObject().put("state", "active").put("id", System.currentTimeMillis())
            .put("start", n.iso()).put("end", n.plusSec(durationOf(t)).iso())
            .put("terms", JSONArray(t)).put("orig", JSONArray(t)).put("cut", JSONObject())
            .put("violations", 0).put("rest", 0).put("owner", owner)
            .put("idle_since", JSONObject.NULL).put("idle_spans", JSONArray()).put("net", JSONObject.NULL).put("first_break", false)
            .put("pre", r1(p)).put("pre_left", r1(p)).put("pre_used", 0)
            .put("supply", if (share == null) JSONObject.NULL else r1(p * share)).put("hl", JSONArray())
            .put("rand", JSONArray()).put("rand_n", 0).put("fog_words", fogWordsJson(java.util.Random()))
        if ("gaze" in t && cam.isNotEmpty()) live.put("cam", cam)
        if (cleanTheme(theme).isNotEmpty()) live.put("theme", cleanTheme(theme))
        if (stash > 0) live.put("stash", r1(stash))                 // 联合行动 (1.0.404): 合约开始前积攒的休息时间收起来 (pre = 0), 合约结束后还回去
        watch.clear()
        save()
    }

    /** 联合行动开始时收起来的休息时间 (秒), 合约结束才还回去. */
    val stash get() = if (active) live.dbl("stash") else 0.0

    /** 把收起来的休息时间拿出来 (联合行动其实没有开始: 还回去). 返回秒数. */
    fun unstash(): Double {
        val x = stash
        if (x > 0) {
            val share = supplyShare(terms)
            live.remove("stash")
            live.put("pre", r1(x)).put("pre_left", r1(x)).put("pre_used", 0)          // 像一开始就没收起来一样: 这部分又是合约前积攒的 (支援短缺照常)
            live.put("supply", if (share == null) JSONObject.NULL else r1(x * share))
            save()
        }
        return x
    }

    /** 结束合约: result = completed / failed / idle / abandoned. 返回这一条记录 (含给出的休息时间). */
    /** 进行中的合约是联合行动: 记下对象的名字 (结束时进合约记录). */
    fun tagJoint(name: String) {
        val n = name.trim().take(40)
        if (active && n.isNotEmpty() && live.optString("joint") != n) { live.put("joint", n); save() }
    }

    fun finish(result: String, at: LocalDateTime? = null, by: String = ""): JSONObject? {
        if (!active) return null
        val now = (at ?: LocalDateTime.now()).withNano(0)
        val plan = endAt ?: now
        val end = if (now.isBefore(plan)) now else plan
        val give = Math.round(reward * restShare(if (result == "completed") 1.0 else progress(end))).toInt()
        val rec = JSONObject().put("id", live.optLong("id")).put("start", live.optString("start")).put("end", end.iso())
            .put("planned", live.optString("end")).put("terms", JSONArray(terms)).put("orig", JSONArray(orig))
            .put("level", level).put("orig_level", origLevel).put("cut", JSONObject(cut.toString()))
            .put("result", result).put("violations", violations).put("reward", give).put("pre_left", preLeft)
            .put("rand", JSONArray(rand))
        if (theme.isNotEmpty()) rec.put("theme", theme)
        live.optString("joint").takeIf { it.isNotEmpty() }?.let { rec.put("joint", it) }       // 联合行动的对象 (统计 → 合约界面显示名字)
        if (stash > 0) rec.put("stash", stash)                                                 // 联合行动开始时收起来的休息时间: 合约结束时还回去
        live.optJSONArray("seals")?.let { if (it.length() > 0) rec.put("seals", JSONArray(it.toString())) }   // 封锁了的记录格 (合约结束后照样锁着)
        live.optJSONObject("slow")?.optString("start")?.takeIf { it.isNotEmpty() }?.let { rec.put("slow", it) }
        history.add(rec)
        live = JSONObject().put("state", "none").put("owner", by).put("first_break", result == "completed")
        save()
        return rec
    }

    /** k = 合约进行了多久 / 总时长 (0 ~ 1). */
    fun progress(now: LocalDateTime): Double {
        val a = startAt ?: return 0.0
        val b = endAt ?: return 0.0
        val total = java.time.Duration.between(a, b).seconds.toDouble()
        if (total <= 0) return 0.0
        return (java.time.Duration.between(a, now).seconds / total).coerceIn(0.0, 1.0)
    }

    /** 现在结束能给多少休息时间 (秒, 见 restShare). */
    fun rewardAt(now: LocalDateTime): Int = if (active) Math.round(reward * restShare(progress(now))).toInt() else 0

    /** 最近结束的一个合约. */
    val last: JSONObject? get() = history.maxByOrNull { it.optString("end") }

    // ---- 到期 / 空闲 ----

    /** 合约里空闲过的时间段: 已经结束的, 加上正在进行的 (idle_since 到此刻). */
    private fun idleSpans(now: LocalDateTime): List<Pair<LocalDateTime, LocalDateTime>> {
        val out = ArrayList<Pair<LocalDateTime, LocalDateTime>>()
        val arr = live.optJSONArray("idle_spans")
        if (arr != null) for (i in 0 until arr.length()) {
            val ab = arr.optJSONArray(i) ?: continue
            val a = parseIso(ab.optString(0)); val b = parseIso(ab.optString(1))
            if (a != null && b != null && b.isAfter(a)) out.add(a to b)
        }
        parseIso(live.strOrNull("idle_since"))?.let { if (now.isAfter(it)) out.add(it to now) }
        return out
    }

    /** 空闲和设备离线共用累计 IDLE_LIMIT 秒 (MECHANICS 18.1, 不要求连续, 两种重叠的部分只算一次):
     *  累计到了就 (到的时刻, 到的时候是不是在设备离线), 还没到 null. offline: 设备离线的时间段 (已经去掉外出期间和本机关着的那段); 不给就只算空闲. */
    private fun cum(now: LocalDateTime, offline: List<Pair<LocalDateTime, LocalDateTime>>?): Pair<LocalDateTime, Boolean>? {
        val lo = startAt ?: return null
        if (!active) return null
        val iv = ArrayList<Triple<LocalDateTime, LocalDateTime, Boolean>>()
        for ((a, b) in idleSpans(now)) iv.add(Triple(maxOf(a, lo), minOf(b, now), false))
        for ((a, b) in offline ?: emptyList()) iv.add(Triple(maxOf(a, lo), minOf(b, now), true))
        val sorted = iv.filter { it.second.isAfter(it.first) }.sortedBy { it.first }
        var total = 0.0
        var edge: LocalDateTime? = null
        for ((a, b, _) in sorted) {
            val s = if (edge == null || a.isAfter(edge)) a else edge
            edge = if (edge == null || b.isAfter(edge)) b else edge
            if (!b.isAfter(s)) continue
            val seg = secondsBetween(s, b)
            if (total + seg >= IDLE_LIMIT) {
                val t = s.plusSec(IDLE_LIMIT - total)
                return t to sorted.any { it.third && it.first.isBefore(t) && !t.isAfter(it.second) }
            }
            total += seg
        }
        return null
    }

    /** 该结束了吗: ("completed" / "idle", 结束的时刻) 或 null. 同时记下空闲从什么时候开始 / 什么时候结束 (只由做自动结束的设备调用).
     *  空闲累计 (不要求连续) 超过 IDLE_LIMIT 就结束; offline: 设备离线的时间段, 给了就和空闲合起来累计 (到的时候在设备离线的不在这里判, 见 offlineDue). */
    fun due(now: LocalDateTime, timerIdle: Boolean, offline: List<Pair<LocalDateTime, LocalDateTime>>? = null): Pair<String, LocalDateTime>? {
        if (!active) return null
        val end = endAt ?: return null
        val since = parseIso(live.strOrNull("idle_since"))
        if (timerIdle) {
            if (since == null) {
                live.put("idle_since", now.iso())
                save()
            }
        } else if (since != null) {
            val old = live.optJSONArray("idle_spans") ?: JSONArray()
            if (now.isAfter(since)) old.put(JSONArray().put(since.iso()).put(now.iso()))
            val keep = JSONArray()
            for (k in maxOf(0, old.length() - 300) until old.length()) keep.put(old.get(k))
            live.put("idle_spans", keep)
            live.put("idle_since", JSONObject.NULL)
            save()
        }
        cum(now, offline)?.let { (t, off) ->
            if (!off && !t.isAfter(if (now.isBefore(end)) now else end)) return "idle" to t
        }
        if (!now.isBefore(end)) return "completed" to end
        return null
    }

    /** 设备离线累计超过 OFFLINE_LIMIT (和空闲共用): (设备名, 失败的时刻) 或 null. devices: (名字, 离线开始的时刻) 此刻离线的设备;
     *  spans: 合约以来设备离线的时间段 (不给就只用 devices 里这一段, 到此刻为止).
     *  离线从合约开始, 以及 floor (本机这次打开程序的时刻: 本机关着时的事由其他设备判定) 之后才算. */
    fun offlineDue(devices: List<Pair<String, LocalDateTime>>, now: LocalDateTime, floor: LocalDateTime,
                   spans: List<Pair<LocalDateTime, LocalDateTime>>? = null): Pair<String, LocalDateTime>? {
        startAt ?: return null
        if (!active) return null
        val off = (spans ?: devices.map { it.second to now }).map { (a, b) -> maxOf(a, floor) to b }
        val (t, isOff) = cum(now, off) ?: return null
        if (!isOff) return null
        return (devices.firstOrNull()?.first ?: "?") to t
    }

    /** 空闲还能持续多久 (秒, 累计的: 之前空闲过的也扣掉); 不在空闲时 null. */
    fun idleLeft(now: LocalDateTime): Double? {
        if (!active || parseIso(live.strOrNull("idle_since")) == null) return null
        val used = idleSpans(now).sumOf { secondsBetween(it.first, it.second) }
        return maxOf(0.0, IDLE_LIMIT - used)
    }

    // ---- 网络禁令: 乐理之灾 / 无言为真 / 禁游令 / 低帧的诅咒 (MECHANICS 18.3) ----

    /** 现在禁止联网的几类 (BANS 之一; 未知变量选中的也算). */
    fun netBans(): List<String> = if (active) BANS.filter { has(it) } else emptyList()

    /** 现在禁止联网的应用 (包名). */
    fun bannedApps(): Set<String> = netBans().flatMap { banApps(it) }.toSet()

    /** 现在封锁的网站 (域名, 子域名也算). */
    fun bannedDomains(): Set<String> = netBans().flatMap { BAN_DOMAINS[it] ?: emptySet() }.toSet()

    /** 点击词条可以解除网络禁令: 开始时选的 (未知变量选中的照旧是点击关闭). */
    fun canLift(id: String): Boolean = active && id in BANS && has(id) && id !in rand

    /** 解除网络禁令扣多少目标生命值: 词条现在的等级. */
    fun liftCost(id: String): Int = maxOf(1, termLevel(id))

    /** 解除网络禁令: 扣掉 liftCost 点目标生命值, 去掉这个词条 (组合里算成员失效; 不算违反, 也不会再响警报).
     *  返回 (是否达到了上限, 扣了几点); 不能解除时 (false, 0). 同 contract.py 的 lift_ban. */
    fun liftBan(id: String): Pair<Boolean, Int> {
        if (!canLift(id)) return false to 0
        val n = liftCost(id)
        downgrade(id, drop = true)
        live.put("violations", violations + n)
        save()
        return (violations >= violationLimit) to n
    }

    /** 违反了词条 id: 记一次, 这个词条降一级 (drop: 直接去掉, 关闭未知变量选中的词条).
     *  返回 (是否达到了上限, 降级后的词条 / "" = 失效). id = "": 不是哪个词条的违反 (整点记录超时未填写), 只记一次. */
    fun violate(id: String, drop: Boolean = false): Pair<Boolean, String> {
        if (!active) return false to ""
        val new = if (id.isEmpty()) "" else downgrade(id, drop)
        live.put("violations", violations + 1)
        save()
        return (violations >= violationLimit) to new
    }

    /** 词条降一级: 系列词条换成低一档的, 只有一档的等级减一; 降到底就失效 (drop: 直接去掉).
     *  返回降级后的词条 ("" = 失效). */
    fun downgrade(id: String, drop: Boolean = false): String {
        val t = terms.toMutableList()
        val i = t.indexOf(id)
        if (i < 0) return ""
        val oldShare = netShare()
        val oldSupply = supplyShare(t)
        val oldRand = rand
        val c = JSONObject(cut.toString())
        val new: String
        when {
            drop -> { t.removeAt(i); c.remove(id); new = "" }
            id in LOWER -> { new = LOWER[id]!!; t[i] = new }
            id in SINGLE && termLevel(id) > 1 -> { c.put(id, c.optInt(id, 0) + 1); new = id }
            else -> { t.removeAt(i); c.remove(id); new = "" }
        }
        live.put("terms", JSONArray(clean(t))).put("cut", c)
        val gone = new.isEmpty() && !drop && id !in oldRand && id !in RECORD
        if (gone && id !in lost) live.put("lost", JSONArray(lost + id))   // 失效了照样检查, 再次触发只响警报
        if (new.isEmpty() && id in oldRand) {        // 未知变量选中的词条因为违反 (或关闭) 失效: 可以再回到词条池一次
            val viol = live.optJSONArray("rand_viol")?.strings() ?: emptyList()
            if (id !in viol) live.put("rand_viol", JSONArray(viol + id))
        }
        // 未知变量选中的词条降级后还是它选中的 (移除的时刻不变)
        if (id in oldRand) {
            live.put("rand", JSONArray(oldRand.mapNotNull { if (it == id) new.ifEmpty { null } else it }))
            live.optJSONObject("rand_until")?.let { till ->
                val at = till.strOrNull(id)
                till.remove(id)
                if (new.isNotEmpty() && at != null) till.put(new, at)
            }
        }
        // 信息阻断: 降一级 = 多给低一档多出来的那部分额度 (从现在用到的地方算起)
        val n = live.optJSONObject("net")
        val newShare = netShare()
        if (n != null && oldShare != null && newShare != null)
            n.put("limit", n.dbl("limit") + n.dbl("base") * (newShare - oldShare))
        // 支援短缺: 同样多给低一档多出来的那部分; 失效了就不再限制
        val newSupply = supplyShare(terms)
        if (newSupply == null) {
            if (gone && id in SUPPLY && !live.isNull("supply")) live.put("supply_lost", live.dbl("supply"))   // 失效时的上限留着
            live.put("supply", JSONObject.NULL)
        }
        else if (oldSupply != null && !live.isNull("supply"))
            live.put("supply", r1(live.dbl("supply") + pre * (newSupply - oldSupply)))
        save()
        return new
    }

    // ---- 未知变量: 合约的第 1, 2, 3 … 个小时开始时 (刚开始时也算) 随机启用一个词条 ----

    /** 现在能被未知变量选中的词条: 1-2 级, 能选 (没有选着, 也不和选着的冲突), 不是录像;
     *  退路封锁不会让目标生命值直接归零. 不选已经选过的; 通过违反失效的词条可以再选中一次
     *  (选中期间违反照常扣目标生命值). */
    fun randomCandidates(): List<String> {
        val t = terms + waiting.keys
        val used = (live.optJSONArray("rand_used")?.strings() ?: emptyList()).toSet()
        val viol = lost.toSet() + (live.optJSONArray("rand_viol")?.strings() ?: emptyList())
        val again = (live.optJSONArray("rand_again")?.strings() ?: emptyList()).toSet()
        return TERMS.map { it.id }.filter { id ->
            ((id !in used && id !in viol) || (id in viol && id !in again)) &&
                BY_ID[id]!!.level in RANDOM_LEVELS && id !in RANDOM_SKIP && id !in t && blockedBy(id, t) == null &&
                needsOf(id, t) == null && !(id in LIFE && lifeOf(terms + id) <= violations)
        }
    }

    /** 到了新的一个小时就判定一次: 抽一个词条 (3 分钟后生效 (wake), 到这个小时结束时移除) 或者施加一个效果.
     *  返回这次的结果 (种类, 值): ("term", 词条) / ("rest_cut", "") / ("rest_add", "") / ("lock", 封锁的格子键或 "")
     *  / ("double", "") / ("slow", "") / ("none", ""); 休息时间的增减由调用方做 (只由做自动结束的设备调用).
     *  程序关着时错过的小时依次补上 (那时抽中的词条到了它那个小时的结束就移除, 不再返回). */
    fun roll(now: LocalDateTime, dice: Dice = Dice(), textOf: ((String) -> String)? = null, auto: String = "",
             fillSec: Long = 0, autoOf: ((String) -> String)? = null): List<Pair<String, String>> {
        if (!active || !has(RANDOM)) return emptyList()
        val a = startAt ?: return emptyList()
        val end = endAt ?: now
        val due = if (now.isBefore(end)) (secondsBetween(a, now) / 3600).toInt() + 1 else 0
        var done = live.optInt("rand_n", 0)
        val out = mutableListOf<Pair<String, String>>()
        while (done < due) {
            done++
            val at = a.plusHours((done - 1).toLong())
            expire(at)
            var n = 1
            var k = 0
            while (n > 0 && k < RANDOM_ROLLS) {
                n--; k++
                val pool = randomCandidates()
                if (pool.isNotEmpty() && dice.roll() < RANDOM_TERM_P) {
                    val id = pool[dice.pick(pool.size)]
                    pick(id, at)
                    out.add("term" to id)
                    continue
                }
                when (val eff = effect(dice)) {
                    "double" -> { n += 2; out.add(eff to "") }
                    "slow" -> { live.put("slow", JSONObject().put("pending", true)); out.add(eff to "") }
                    "lock" -> out.add(eff to lockCell(now, dice, textOf, auto, fillSec, autoOf))
                    else -> out.add(eff to "")
                }
            }
            live.put("rand_n", done)
            save()
        }
        expire(now)
        val w = waiting
        return out.filter { it.first != "term" || it.second in w }
    }

    /** 未知变量在 at 开始的这个小时抽中了 id: 记下选过 (通过违反失效后再选中的记下用掉了这一次). */
    fun pick(id: String, at: LocalDateTime) {
        val viol = lost.toSet() + (live.optJSONArray("rand_viol")?.strings() ?: emptyList())
        val used = live.optJSONArray("rand_used")?.strings() ?: emptyList()
        if (id in viol) live.put("rand_again", JSONArray((live.optJSONArray("rand_again")?.strings() ?: emptyList()) + id))
        if (id !in used) live.put("rand_used", JSONArray(used + id))
        putWaiting(waiting + (id to (at.plusMinutes(RANDOM_DELAY_MIN) to at.plusHours(1))))
    }

    // ---- 未知变量的效果 ----

    // ---- 封锁 (未知变量 / 记录封锁, MECHANICS 18.4): 只锁已经填写了的整小时格, 合约结束后照样锁着 ----
    // 存在 "seals" 里 ([开始, 结束] 都是整小时). 旧版本的 "locks" (会锁还没填写 / 细化规范的半小时格) 不再算. 同 contract.py.

    /** 这一小时已经填写了 (自己填的或超时自动记录的): 细化规范的小时要两个半小时都填了; 休息中没填写的格子不算. */
    private fun filled(a: LocalDateTime, key: String, text: String, textOf: (String) -> String, auto: String,
                       autoOf: ((String) -> String)?): Boolean {
        if (text.isBlank()) return false
        if (fineHour(a) && !listOf(1, 2).all { textOf("$key/$it").isNotBlank() }) return false
        return !restCell(a, a.plusHours(1), text, auto, autoOf)
    }

    /** 今天的整点记录页上的行 (昨天 23:00 ~ 今天 23:00, 整小时) 中已经结束的: (键, 开始, 结束). */
    private fun todayRows(now: LocalDateTime): List<Triple<String, LocalDateTime, LocalDateTime>> {
        val day0 = now.toLocalDate().atStartOfDay()
        return (0 until 24).map { r -> day0.plusHours((r - 1).toLong()) }
            .filter { !it.plusHours(1).isAfter(now) }
            .map { a -> Triple("${a.toLocalDate()}/${a.hour}", a, a.plusHours(1)) }
    }

    /** 可以封锁的格子: 今天的整点记录页上的一行, 已经结束、已经填写了、还没被锁. */
    fun lockPool(now: LocalDateTime, textOf: (String) -> String, auto: String, fillSec: Long,
                 autoOf: ((String) -> String)? = null): List<Triple<String, LocalDateTime, LocalDateTime>> =
        todayRows(now).filter { (k, a, b) ->
            val t = textOf(k)
            filled(a, k, t, textOf, auto, autoOf) && !hourLocked(a, b, t, now, fillSec, auto, autoOf, k)
        }

    private fun addSeals(spans: List<Pair<LocalDateTime, LocalDateTime>>) {
        val arr = JSONArray((live.optJSONArray("seals") ?: JSONArray()).toString())
        val have = (0 until arr.length()).map { arr.optJSONArray(it)?.toString() }.toMutableSet()
        spans.forEach { (a, b) -> val v = JSONArray(listOf(a.iso(), b.iso())); if (have.add(v.toString())) arr.put(v) }
        live.put("seals", arr)
    }

    /** 未知变量: 随机封锁一个可以封锁的格子 (lockPool). 返回格子的键 ("日期/小时"); 没有可以封锁的返回 "". */
    fun lockCell(now: LocalDateTime, dice: Dice = Dice(), textOf: ((String) -> String)? = null, auto: String = "",
                 fillSec: Long = 0, autoOf: ((String) -> String)? = null): String {
        if (!active || textOf == null || fillSec <= 0) return ""
        val pool = lockPool(now, textOf, auto, fillSec, autoOf)
        if (pool.isEmpty()) return ""
        val (k, a, b) = pool[dice.pick(pool.size)]
        addSeals(listOf(a to b))
        save()
        return k
    }

    /** 记录封锁 (18.4): 每次完成填写时, 另外随机封锁 SEAL_EXTRA 个可以封锁的格子 (lockPool). */
    fun sealExtra(now: LocalDateTime, dice: Dice = Dice(), textOf: ((String) -> String)? = null, auto: String = "",
                  fillSec: Long = 0, autoOf: ((String) -> String)? = null): List<String> {
        if (!active || !has("seal") || textOf == null || fillSec <= 0) return emptyList()
        val pool = lockPool(now, textOf, auto, fillSec, autoOf).toMutableList()
        val picks = mutableListOf<Triple<String, LocalDateTime, LocalDateTime>>()
        repeat(minOf(SEAL_EXTRA, pool.size)) { picks.add(pool.removeAt(dice.pick(pool.size))) }
        if (picks.isEmpty()) return emptyList()
        addSeals(picks.map { it.second to it.third })
        save()
        return picks.map { it.first }
    }

    /** 记录封锁 (每秒调用): 和合约重叠、已经结束、已经填写了的整小时格记进 seals, 合约结束后照样锁着. 返回记了新的没有. */
    fun sealFilled(now: LocalDateTime, textOf: (String) -> String, auto: String, autoOf: ((String) -> String)? = null): Boolean {
        val s0 = startAt
        if (!active || s0 == null || !("seal" in orig || has("seal"))) return false
        val have = (live.optJSONArray("seals") ?: JSONArray()).let { arr -> (0 until arr.length()).mapNotNull { arr.optJSONArray(it)?.toString() }.toSet() }
        val new = todayRows(now).filter { (k, a, b) ->
            s0.isBefore(b) && JSONArray(listOf(a.iso(), b.iso())).toString() !in have && filled(a, k, textOf(k), textOf, auto, autoOf)
        }
        if (new.isEmpty()) return false
        addSeals(new.map { it.second to it.third })
        save()
        return true
    }

    /** 封锁了的记录格: 进行中的合约的, 加上结束了的所有合约的 (合约结束后照样锁着). */
    fun locks(): List<Pair<LocalDateTime, LocalDateTime>> {
        val srcs = listOfNotNull(if (active) live.optJSONArray("seals") else null) + history.mapNotNull { it.optJSONArray("seals") }
        return srcs.flatMap { arr ->
            (0 until arr.length()).mapNotNull { i ->
                val v = arr.optJSONArray(i) ?: return@mapNotNull null
                val a = parseIso(v.optString(0, "")) ?: return@mapNotNull null
                val b = parseIso(v.optString(1, "")) ?: return@mapNotNull null
                a to b
            }
        }
    }

    /** 开始专注: 等着的阻滞落到这段专注上 (专注时间按 RANDOM_SLOW 增长). 返回落上了没有.
     *  阻滞只对合约内的专注生效: 合约已经结束 / 这段专注开始于合约结束之后时不落上. */
    fun slowBind(start: LocalDateTime): Boolean {
        if (!slowPending) return false
        val e = endAt ?: return false
        if (!start.isBefore(e)) return false
        live.put("slow", JSONObject().put("start", start.iso()))
        save()
        return true
    }

    val slowPending: Boolean get() = active && live.optJSONObject("slow")?.optBoolean("pending") == true

    /** 阻滞让这段专注按 RANDOM_SLOW 增长到什么时候 (合约结束的时刻); 没有阻滞时 null. */
    fun slowUntil(start: LocalDateTime?): LocalDateTime? {
        val mark = start?.iso() ?: return null
        if (active && live.optJSONObject("slow")?.optString("start") == mark) return endAt
        return history.takeLast(3).firstOrNull { it.optString("slow") == mark }?.let { parseIso(it.optString("end")) }
    }

    /** 开始于 start 的这段专注现在按多少增长: 阻滞 RANDOM_SLOW (只到合约结束), 之后 1. */
    fun focusRate(start: LocalDateTime?, now: LocalDateTime = LocalDateTime.now()): Double {
        val until = slowUntil(start) ?: return 1.0
        return if (now.isBefore(until)) RANDOM_SLOW else 1.0
    }

    /** 这一段专注计入的分钟数: 阻滞只减慢合约内的那部分时间, 合约结束后的部分按正常速度 (MECHANICS 18.3). */
    fun focusMinutes(start: LocalDateTime?, seconds: Double): Double {
        val s = maxOf(0.0, seconds)
        val until = slowUntil(start) ?: return s / 60.0
        if (start == null) return s / 60.0
        val left = maxOf(0.0, secondsBetween(start, until))     // 合约里还剩多少秒
        val inside = minOf(s, left)
        return (inside * RANDOM_SLOW + (s - inside)) / 60.0
    }

    /** 积攒的休息时间减少到 carry: 合约开始前的那部分最多剩这么多 (先减合约中得到的). */
    fun preCap(carry: Double) {
        if (active && preLeft > carry) {
            live.put("pre_left", r1(maxOf(0.0, carry)))
            save()
        }
    }

    /** 未知变量抽中了, 还没生效的词条 → (生效的时刻, 移除的时刻). */
    val waiting: Map<String, Pair<LocalDateTime, LocalDateTime>> get() {
        val w = (if (active) live.optJSONObject("rand_wait") else null) ?: return emptyMap()
        val out = linkedMapOf<String, Pair<LocalDateTime, LocalDateTime>>()
        for (k in w.keys()) {
            val v = w.optJSONArray(k) ?: continue
            val a = parseIso(v.optString(0, "")) ?: continue
            val b = parseIso(v.optString(1, "")) ?: continue
            if (k in BY_ID) out[k] = a to b
        }
        return out
    }

    private fun putWaiting(w: Map<String, Pair<LocalDateTime, LocalDateTime>>) {
        val o = JSONObject()
        w.forEach { (k, v) -> o.put(k, JSONArray(listOf(v.first.iso(), v.second.iso()))) }
        live.put("rand_wait", o)
    }

    /** 抽中的词条到了生效的时刻就启用 (到它那个小时结束时移除). 返回启用的词条. */
    fun wake(now: LocalDateTime): List<String> {
        val w = waiting
        val due = w.filter { !it.value.first.isAfter(now) }.keys
        if (due.isEmpty()) return emptyList()
        putWaiting(w.filterKeys { it !in due })
        val out = mutableListOf<String>()
        for (id in due) {
            val until = w[id]!!.second
            if (now.isBefore(until) && id !in terms && blockedBy(id, terms) == null && needsOf(id, terms) == null) {
                enable(id, until); out.add(id)
            }
        }
        save()
        return out
    }

    /** 合约中途启用一个词条: 开始时才定下来的效果在这里补上 (支援短缺: 能用多少; 信息阻断: 重新记下额度).
     *  until: 到这个时刻移除. */
    fun enable(id: String, until: LocalDateTime? = null) {
        val t = clean(terms + id)
        live.put("terms", JSONArray(t)).put("rand", JSONArray(rand + id))
        if (id in HOUR_TERMS) live.put("hour_forced", true)   // 整点记录在这次合约中一直开启 (词条移除后也是)
        val till = JSONObject((live.optJSONObject("rand_until") ?: JSONObject()).toString())
        till.remove(id)
        if (until != null) till.put(id, until.iso())
        live.put("rand_until", till)
        if (id in SUPPLY) live.put("supply", r1(maxOf(pre * (supplyShare(t) ?: 1.0), preUsed)))
        if (id in NET_SHARE) live.remove("net")       // 之前选中过又移除了: 按现在的剩余额度重新算
        save()
    }

    /** 未知变量选中的这个词条什么时候移除 (选中的那个小时结束时); 一直有效时 null. */
    fun randUntil(id: String): LocalDateTime? =
        if (id in rand) parseIso(live.optJSONObject("rand_until")?.strOrNull(id)) else null

    /** 未知变量选中的词条: 那个小时结束了就移除 (不算违反; 还没生效的也去掉). 返回移除的 (已生效的) 词条. */
    fun expire(now: LocalDateTime): List<String> {
        val w = waiting
        if (w.values.any { !it.second.isAfter(now) }) {
            putWaiting(w.filterValues { it.second.isAfter(now) })
            save()
        }
        val till = (if (active) live.optJSONObject("rand_until") else null) ?: return emptyList()
        val gone = till.keys().asSequence().toList().filter { k -> parseIso(till.strOrNull(k))?.isAfter(now) != true }
        if (gone.isEmpty()) return emptyList()
        val r = rand
        val out = gone.filter { it in r }
        live.put("terms", JSONArray(terms.filter { it !in out })).put("rand", JSONArray(r.filter { it !in out }))
        gone.forEach { till.remove(it) }
        save()
        return out
    }

    // ---- 合约开始前积攒的休息时间 (暂停不打折; 支援短缺) ----
    // 一次休息 = 建议休息时长 + 积攒的休息时间; 先用合约中得到的, 合约开始前积攒的放在最后用.

    val pre get() = if (active) live.dbl("pre") else 0.0
    /** 还在积攒的休息时间里的那部分 (没用掉, 也没有拿进正在进行的休息). */
    val preLeft get() = if (active) live.dbl("pre_left") else 0.0
    val preUsed get() = if (active) live.dbl("pre_used") else 0.0

    /** 开始休息, 积攒的 carry 秒全部拿进这次休息: 其中合约开始前的有多少 (从 pre_left 里拿走). */
    fun preTake(carry: Double): Double {
        if (!active) return 0.0
        val x = minOf(maxOf(0.0, carry), preLeft)
        if (x > 0) {
            live.put("pre_left", r1(preLeft - x))
            save()
        }
        return x
    }

    /** 一次休息结束 (back = 暂停时还给积攒的那部分合约开始前的时间, 自然结束时 0). */
    fun preSettle(taken: Double, back: Double) {
        if (!active) return
        val t = maxOf(0.0, taken)
        val b = back.coerceIn(0.0, t)
        live.put("pre_left", r1(preLeft + b)).put("pre_used", r1(preUsed + t - b))
        save()
    }

    private fun supplyShare(t: Collection<String>): Double? = t.mapNotNull { SUPPLY[it] }.minOrNull()
    fun supplyTerm(): String = terms.firstOrNull { it in SUPPLY } ?: ""
    /** 支援短缺: 合约开始前积攒的休息时间最多能用多少秒 (null = 不限). */
    val supplyLimit: Double? get() = if (supplyTerm().isEmpty() || live.isNull("supply")) null else live.dbl("supply")

    /** 正在休息 (还剩 left 秒, 这次休息里有 taken 秒是合约开始前的): 再过多少秒就用超了 (null = 这次用不超). */
    fun supplyUntil(left: Double, taken: Double): Double? {
        val lim = supplyLimit ?: return null
        if (taken <= 0) return null
        val cross = taken - (lim - preUsed)
        if (cross <= 0) return null
        return maxOf(0.0, left - cross)
    }

    /** 支援短缺要检查的词条: 选着的, 或者已经失效的 (按失效时的上限). */
    fun supplyWatch(): String = supplyTerm().ifEmpty { if (live.has("supply_lost")) lostOf(SUPPLY) else "" }

    /** 支援短缺: 合约开始前积攒的休息时间用超了 (正在休息时按已经用掉的算).
     *  已经失效的: 按失效时的上限, 还在继续用就返回它 (只响警报). */
    fun supplyCheck(left: Double, taken: Double): String {
        val used = preUsed + maxOf(0.0, taken - maxOf(0.0, left))
        val id = supplyTerm()
        if (id.isEmpty()) {
            val l = supplyWatch().ifEmpty { return "" }
            val last = watchUsed["supply"] ?: used
            watchUsed["supply"] = used
            return if (used > live.dbl("supply_lost") + 0.5 && used > last + 0.5) l else ""
        }
        val lim = supplyLimit ?: return ""
        return if (used > lim + 0.5) id else ""
    }

    // ---- 词条的效果 ----

    /** 只能用剩余联网时间的几成 (null = 不限). */
    fun netShare(): Double? = terms.mapNotNull { NET_SHARE[it] }.minOrNull()
    fun fog() = has("fog")

    /** 黑雾时整点记录的假内容: 开始合约时抽好的 FOG_SLOTS 组 [动词, 量词, 名词] 编号 (随合约同步, 两端一样).
     *  以前开始的合约没有这一项: 用合约 id 当种子补一份. 同 contract.py 的 fog_words. */
    fun fogWords(): List<IntArray> {
        val w = if (active) live.optJSONArray("fog_words") else null
        val arr = if (w != null && w.length() > 0 && (0 until w.length()).all { w.optJSONArray(it)?.length() == 3 }) w
            else fogWordsJson(java.util.Random(id))
        return (0 until arr.length()).map { i -> arr.getJSONArray(i).let { a -> IntArray(3) { a.optInt(it) } } }
    }
    /** 选了整点记录的词条: 整点记录关着时, 这次合约中照样开启. */
    fun hourForced() = terms.any { it in HOUR_TERMS } || (active && live.optBoolean("hour_forced"))
    /** 细化规范: 这一小时 (按开始时刻) 和进行中的合约重叠, 记录改为每 30 分钟一次.
     *  细化规范生效过的小时 (markFine 记下的) 合约中一直分成两格; 合约结束后全部恢复成一小时一格. 同 contract.py 的 fine_hour. */
    fun fineHour(slotStart: LocalDateTime): Boolean {
        if (!active) return false
        val key = slotStart.withMinute(0).withSecond(0).withNano(0).iso()
        if (key in (live.optJSONArray("fine_h")?.strings() ?: emptyList())) return true
        if (!has("fine")) return false
        val a = startAt ?: return false
        val b = endAt ?: return false
        return a.isBefore(slotStart.plusHours(1)) && slotStart.isBefore(b)
    }

    /** 细化规范生效时记下这个钟点 (每秒调用): 之后词条没了, 这一小时也照样分成两格. 返回记了没有. */
    fun markFine(now: LocalDateTime): Boolean {
        if (!active || !has("fine")) return false
        val key = now.withMinute(0).withSecond(0).withNano(0).iso()
        val marks = live.optJSONArray("fine_h")?.strings() ?: emptyList()
        if (key in marks) return false
        live.put("fine_h", JSONArray(marks + key))
        save()
        return true
    }
    fun windowLimit(): Int = terms.mapNotNull { WINDOWS[it] }.minOrNull() ?: 0
    fun restFactor(): Double = restFactorOf(mine)

    /** (组合, 状态) 现在的样子: 效果栏 (第 3 页) 照着画. */
    fun combos(): List<Pair<Combo, String>> {
        val t = mine
        val o = if (active) orig else emptyList()
        return COMBOS.map { it to comboState(it, t, if (active) o else null) }
    }

    /** 凑齐了的组合的成员词条 → 颜色 (界面上框住它们). */
    fun comboMarks(): Map<String, String> = comboMarks(mine)

    // ---- 软规则: 有没有违反 (由调用方算作违反: violate) ----

    fun netTerm(): String = terms.firstOrNull { it in NET_SHARE } ?: ""

    /** 信息阻断 / 信息隔绝: 合约开始时 (以及合约中换日时) 记下当时的剩余额度, 只能用它的几成, 不能借贷.
     *  返回 (要降级的词条, "loan" / "over"), 没有违反时 null (只由做自动结束的设备调用, 额度是各设备共用的).
     *  已经失效的: 照样按失效时的额度看, 还在继续用超 / 又借贷了就返回它 (只响警报). */
    fun netCheck(used: Double, bonus: Double, raw: Double, date: String): Pair<String, String>? {
        val id = netTerm().ifEmpty { lostOf(NET_SHARE) }.ifEmpty { return null }
        val n = live.optJSONObject("net")
        if (n == null || n.optString("date") != date) {
            val r = maxOf(0.0, raw)
            live.put("net", JSONObject().put("date", date).put("base", r1(r)).put("bonus", r1(bonus))
                .put("limit", r1(used + r * NET_SHARE[id]!!)))
            save()
            return null
        }
        if (bonus > n.dbl("bonus") + 0.5) {
            n.put("bonus", r1(bonus))
            save()
            return id to "loan"
        }
        var over = used > n.dbl("limit") + 0.5
        if (echo(id)) {                                    // 失效后: 还在继续用才算
            val last = watchUsed["net"] ?: used
            watchUsed["net"] = used
            over = over && used > last + 0.5
        }
        return if (over) id to "over" else null
    }

    private fun r1(x: Double) = Math.round(x * 10) / 10.0

    /** 合约还允许用多少联网额度 (秒); 没有信息阻断时 null. */
    fun netLeft(used: Double): Double? {
        if (netTerm().isEmpty()) return null
        val n = live.optJSONObject("net") ?: return null
        return maxOf(0.0, n.dbl("limit") - used)
    }

    /** 此刻是不是已经超了 (只记在本机): 只在刚越过的那一下算一次违反, 回到限额以内后再越过才再算. */
    private val watch = HashMap<String, Boolean>()
    /** 失效后的信息阻断 / 支援短缺: 上次看到的用量 (只记在本机). */
    private val watchUsed = HashMap<String, Double>()
    private fun edge(key: String, over: Boolean): Boolean {
        val was = watch[key] ?: false
        watch[key] = over
        return over && !was
    }

    /** 软词条的计数 (黑雾的切页面, 全频道阻塞干扰被禁止的程序): 每台设备记自己的次数, 存在合约里随同步, 各设备加起来算;
     *  这个钟点里每满 limit 次返回 true (算一次违反, 用掉的记在 used). 换钟点清零. 同 contract.py 的 _tally. */
    private fun tally(kind: String, now: LocalDateTime, me: String, limit: Int): Boolean {
        val hour = now.withMinute(0).withSecond(0).withNano(0).iso()
        val t = live.optJSONObject("tally") ?: JSONObject()
        var k = t.optJSONObject(kind)
        if (k == null || k.optString("h") != hour) k = JSONObject().put("h", hour).put("n", JSONObject()).put("used", 0)
        val n = k.optJSONObject("n") ?: JSONObject()
        val dev = me.ifEmpty { "?" }
        n.put(dev, n.optInt(dev) + 1)
        k.put("n", n)
        val total = n.keys().asSequence().sumOf { n.optInt(it) }
        val hit = total - k.optInt("used") >= limit
        if (hit) k.put("used", k.optInt("used") + limit)
        live.put("tally", t.put(kind, k))
        save()
        return hit
    }

    /** 这个钟点里还没算成违反的次数 (各设备合计). */
    fun tallyCount(kind: String, now: LocalDateTime): Int {
        val k = if (active) live.optJSONObject("tally")?.optJSONObject(kind) else null
        if (k == null || k.optString("h") != now.withMinute(0).withSecond(0).withNano(0).iso()) return 0
        val n = k.optJSONObject("n") ?: return 0
        return n.keys().asSequence().sumOf { n.optInt(it) } - k.optInt("used")
    }

    /** 黑雾: 合约中要切到计时器以外的页面 (打不开的设置也算) 记一次; 这个钟点里 (各设备合计) 满 FOG_SWITCHES 次返回 "fog"
     *  (算一次违反, 重新计). 每个钟点清零. 失效后照样数 (再次触发只响警报). 同 contract.py 的 fog_switch. */
    fun fogSwitch(now: LocalDateTime, me: String = ""): String {
        if (!active || !watching("fog")) return ""
        return if (tally("fog", now, me, FOG_SWITCHES)) "fog" else ""
    }

    /** 全频道阻塞干扰: 打开的应用被名单禁止 (锁住) 记一次; 这个钟点里 (各设备合计) 满 JAM_BLOCKS 次返回 "jam"
     *  (算一次违反, 重新计). 每个钟点清零. 失效后照样数. 同 contract.py 的 jam_block. */
    fun jamBlock(now: LocalDateTime, me: String = ""): String {
        if (!active || !watching("jam")) return ""
        return if (tally("jam", now, me, JAM_BLOCKS)) "jam" else ""
    }

    /** 通道阻塞: (要检查的词条, 上限); 已经失效的按失效前的上限. 没有时 ("", 0). */
    fun windowWatch(): Pair<String, Int> {
        val id = (terms.firstOrNull { it in WINDOWS } ?: "").ifEmpty { lostOf(WINDOWS) }
        return id to (WINDOWS[id] ?: 0)
    }

    /** 通道阻塞: 专注中后台的应用数 (Android 上的"窗口数") 超过词条的上限 (越过的那一下算一次). */
    fun windowCheck(n: Int): String {
        val (id, lim) = windowWatch()
        if (lim == 0 || id.isEmpty()) return ""
        return if (edge("win", n > lim)) id else ""
    }

    /** 离开专注时段: 通道阻塞的"越过"状态清掉, 下次专注重新算. */
    fun windowReset() {
        edge("win", false)
    }

    /** 禁止打开这一类应用 (BANS 之一) 的是哪个词条: 它自己; 不禁止时 "". */
    fun banTerm(kind: String): String = if (watching(kind)) kind else ""

    /** 乐理之灾 / 无言为真 / 禁游令 / 低帧的诅咒: 开着这一类应用.
     *  每一类只在从没有到有的那一下算一次. 返回要降级的词条. */
    fun banCheck(kind: String, hit: Boolean): String {
        val id = banTerm(kind)
        return if (id.isNotEmpty() && edge(kind, hit)) id else ""
    }

    /** 合约中要录什么: camera (目光) / screen (刻痕).
     *  me: 本机的设备 id —— 目光只由开始时选定的那台设备 (cam) 录; 没有记下 cam 的 (旧版本开始的) 各台都录. */
    fun records(me: String? = null): List<String> {
        val out = terms.mapNotNull { RECORD[it] }.toMutableList()
        val c = cam
        if (me != null && c.isNotEmpty() && c != me) out.remove("camera")
        return out
    }

    /** 目光由哪台设备的摄像头录 (设备 id; "" = 没有记下). */
    val cam: String get() = if (active) live.optString("cam", "") else ""

    /** 抑制: 用了快速访问. */
    fun quickCheck(): String = if (watching("suppress")) "suppress" else ""

    /** 纵深推进: 结束的这段专注不到要求的时长. */
    fun focusCheck(seconds: Double): String {
        val id = (terms.firstOrNull { it in DEEP } ?: "").ifEmpty { lostOf(DEEP) }.ifEmpty { return "" }
        return if (seconds < DEEP[id]!!) id else ""
    }

    /** 静默协议: 专注中处于联网状态 (只在刚变成这样的那一下算一次). */
    fun quietCheck(hit: Boolean): String = if (watching("quiet") && edge("quiet", hit)) "quiet" else ""

    /** 禁止囤囤鼠!: 提前结束了休息 (软规则: 照样能结束, 算一次违反). */
    fun hoardCheck(): String = if (watching("hoard")) "hoard" else ""

    /** 侵蚀: 网络申请的冷静期乘多少. */
    fun cooldownFactor(): Double = terms.mapNotNull { COOLDOWN_X[it] }.maxOrNull() ?: 1.0

    /** 一段专注换来的休息时间 (秒, 已乘"休息时间倍率"). 返回给出的休息时间 (乘了疲惫);
     *  完成合约的奖励另外按等级给 (reward). */
    fun bookRest(seconds: Double): Double {
        val now = maxOf(0.0, seconds) * restFactor()
        live.put("rest", r1(rest + now))
        save()
        return now
    }

    /** 一段专注的标签, 按开始时刻 (MECHANICS 18.2): 开始于哪个合约里 (进行中的, 或已经结束的) 就是那个合约的 id
     *  ("合约"专注), 不在任何合约里是 0 ("普通"专注). 同 contract.py 的 focus_tag. */
    fun focusTag(start: LocalDateTime?): Long {
        if (start == null) return 0L
        val a = startAt
        if (active && a != null && !a.isAfter(start)) return id
        for (h in history) {
            val hs = parseIso(h.optString("start")) ?: continue
            val he = parseIso(h.optString("end")) ?: continue
            if (!start.isBefore(hs) && start.isBefore(he)) return h.optLong("id", 0L)
        }
        return 0L
    }

    /** 这个 id 的合约已经顺利完成了. */
    fun completed(cid: Long): Boolean =
        cid != 0L && history.any { it.optLong("id", 0L) == cid && it.optString("result") == "completed" }

    /** 完成之后才结束的专注, 开始于刚完成的合约里: 按那个合约的疲惫给 (未知变量选中的不算组合). */
    fun bookRestAfter(seconds: Double, start: LocalDateTime): Double {
        val h = last ?: return seconds
        val hs = parseIso(h.optString("start"))
        val he = parseIso(h.optString("end"))
        if (h.optString("result") == "completed" && hs != null && he != null && !start.isBefore(hs) && start.isBefore(he)) {
            val rand = (h.optJSONArray("rand")?.strings() ?: emptyList()).toSet()
            val t = (h.optJSONArray("terms")?.strings() ?: emptyList()).filter { it !in rand }
            val f = restFactorOf(t)
            return seconds * f
        }
        return seconds
    }

    /** 完成合约后的第一次休息: 用掉这个标记. */
    fun takeFirstBreak(): Boolean {
        if (active || !live.optBoolean("first_break", false)) return false
        live.put("first_break", false)
        save()
        return true
    }

    // ---- 整点记录: 超时未填写算一次违反; 记录封锁 ----

    /** 各个合约 (结束了的和进行中的) 的 (开始, 结束); term: 只要选了这个词条的. */
    private fun periods(now: LocalDateTime, term: String = ""): List<Pair<LocalDateTime, LocalDateTime>> {
        val out = history.mapNotNull { h ->
            val a = parseIso(h.optString("start")) ?: return@mapNotNull null
            val b = parseIso(h.optString("end")) ?: return@mapNotNull null
            val t = (h.optJSONArray("orig") ?: h.optJSONArray("terms"))?.strings() ?: emptyList()
            if (term.isNotEmpty() && term !in t) return@mapNotNull null
            a to b
        }.toMutableList()
        if (term.isEmpty() || term in orig) startAt?.let { out.add(it to now) }
        return out
    }

    /** 进行中的合约里已经结束的记录格: (键, 开始, 结束).
     *  键是 "日期/小时", 细化规范的两个半小时是 "日期/小时/1" "日期/小时/2". */
    fun hourUnits(now: LocalDateTime, ahead: Boolean = false): List<Triple<String, LocalDateTime, LocalDateTime>> {
        val a = startAt ?: return emptyList()
        val e = endAt ?: now
        val b = if (ahead || !now.isBefore(e)) e else now     // ahead: 还没结束的也要 (到合约结束为止)
        val out = mutableListOf<Triple<String, LocalDateTime, LocalDateTime>>()
        var h = a.withMinute(0).withSecond(0).withNano(0)
        while (h.isBefore(b)) {
            val key = "${h.toLocalDate()}/${h.hour}"
            val parts = if (fineHour(h)) listOf(Triple("$key/1", h, h.plusMinutes(30)), Triple("$key/2", h.plusMinutes(30), h.plusHours(1)))
                else listOf(Triple(key, h, h.plusHours(1)))
            out += parts.filter { it.second.isBefore(b) && a.isBefore(it.third) && (ahead || !it.third.isAfter(now)) }
            h = h.plusHours(1)
        }
        return out
    }

    /** 合约中过了填写时限还没填写的记录格 (空着, 或者是超时自动记录的内容): 每格只算一次违反.
     *  返回新算的键 (只由做自动结束的设备调用). */
    fun hourMisses(now: LocalDateTime, fillSec: Long, textOf: (String) -> String, auto: String,
                   autoOf: ((String) -> String)? = null): List<String> {
        if (!active) return emptyList()
        val old = live.optJSONArray("hl")?.strings() ?: emptyList()
        val seen = old.toMutableSet()
        val new = mutableListOf<String>()
        val rest = live.optJSONArray("rest_h")?.strings()?.toSet() ?: emptySet()
        for ((key, a, b) in hourUnits(now)) {
            if (key in seen || b.plusSeconds(cellFill(a, b, fillSec)).isAfter(now)) continue
            seen.add(key)
            if (key !in rest && isAuto(textOf(key), key, auto, autoOf)) new.add(key)   // 休息中没填写的不算违反
        }
        if (seen.size != old.size) {
            live.put("hl", JSONArray(seen.sorted()))
            save()
        }
        return new
    }

    /** 休息中 (每秒调用): 合约里还在补填时限里, 还没填写 (空着 / 超时自动记录的内容) 的记录格记下来 (rest_h, 随同步只增不删).
     *  这些格子之后超时不算违反, 黑雾不盖住, 一直能填 (记录封锁也不锁), 自己填写了以后才照常 (MECHANICS 18.4). 同 contract.py. */
    fun markRestCells(now: LocalDateTime, fillSec: Long, textOf: (String) -> String, auto: String,
                      autoOf: ((String) -> String)? = null): Boolean {
        if (!active) return false
        val have = live.optJSONArray("rest_h")?.strings()?.toSet() ?: emptySet()
        val new = hourUnits(now).filter { (key, a, b) ->
            key !in have && now.isBefore(b.plusSeconds(cellFill(a, b, fillSec))) && isAuto(textOf(key), key, auto, autoOf)
        }.map { it.first }
        if (new.isEmpty()) return false
        live.put("rest_h", JSONArray((have + new).sorted()))
        save()
        return true
    }

    /** 记录格的键 → (开始, 结束). */
    private fun keySpan(key: String): Pair<LocalDateTime, LocalDateTime>? {
        val p = key.split("/")
        val h = runCatching { java.time.LocalDate.parse(p[0]).atTime(p[1].toInt(), 0) }.getOrNull() ?: return null
        if (p.size == 3) {
            val a = h.plusMinutes(if (p[2] == "2") 30 else 0)
            return a to a.plusMinutes(30)
        }
        return h to h.plusHours(1)
    }

    /** 休息中没填写的记录格 (markRestCells), 现在还没自己填写: 黑雾不盖住, 能填. */
    fun restCell(start: LocalDateTime, end: LocalDateTime, text: String, auto: String, autoOf: ((String) -> String)? = null): Boolean {
        if (!active) return false
        val key = "${start.toLocalDate()}/${start.hour}"
        if (!isAuto(text, key, auto, autoOf)) return false
        return (live.optJSONArray("rest_h")?.strings() ?: emptyList()).any { k ->
            keySpan(k)?.let { (a, b) -> a.isBefore(end) && start.isBefore(b) } ?: false
        }
    }

    private fun isAuto(text: String, key: String, auto: String, autoOf: ((String) -> String)?): Boolean {
        val wanted = try { autoOf?.invoke(key) ?: auto } catch (e: Exception) { auto }
        return text in setOf("", wanted)
    }

    /** 这个记录格在记录封锁的范围里 (填写后就不能再改, 界面上提交前先确认): 只在进行中、选了记录封锁的合约里,
     *  和这个合约重叠的格子. 合约结束后 / 没选记录封锁时都不算. 同 contract.py 的 hour_sealed. */
    fun hourSealed(start: LocalDateTime, end: LocalDateTime, now: LocalDateTime = LocalDateTime.now()): Boolean {
        if (!start.isBefore(now)) return false
        val a = startAt
        return active && a != null && ("seal" in orig || has("seal")) && a.isBefore(end)
    }

    /** 记录封锁: 进行中的合约选了这个词条时, 和合约重叠的记录格已经填写了的 (自己填的, 或者超时自动记录的) 就不能再改,
     *  没填的照常能填 (这条只在合约中). 封锁了的格子 (seals, 都是填写了的) 合约结束后照样锁着. */
    fun hourLocked(start: LocalDateTime, end: LocalDateTime, text: String, now: LocalDateTime, fillSec: Long,
                   auto: String, autoOf: ((String) -> String)? = null, key: String = ""): Boolean {
        if (restCell(start, end, text, auto, autoOf)) return false   // 休息中没填写的格子: 自己填写之前一直能填
        if (locks().any { (a, b) -> a.isBefore(end) && start.isBefore(b) }) return true
        if (text.isBlank()) return false          // 没填的照常能填; 已经填写了的 (手动 / 自动) 不能再改
        return hourSealed(start, end, now)
    }

    /** 记录格的补填时限: 细化规范的半小时格只有 30 min (MECHANICS 18.4). */
    private fun cellFill(start: LocalDateTime, end: LocalDateTime, fillSec: Long): Long =
        if (!end.isAfter(start.plusMinutes(30))) minOf(fillSec, 1800L) else fillSec

    // ---- 设备同步 ----

    fun doc(): Map<String, Any?> {
        val out = mutableMapOf<String, Any?>("live" to JSONObject(live.toString()),
            "history" to JSONArray(history.map { JSONObject(it.toString()) }))
        for (v in voided) out["void:$v"] = 1          // 每个作废的 id 单独一项: 同步时只会增加
        return out
    }

    // ---- 时间重叠的两个合约 (例如一台设备用 Adapter 断网期间各自开始了合约, MECHANICS 15.5) ----

    /** 冲突里一个合约的摘要: id, 起止, 危机等级, 词条, 结果 ("" = 进行中); 进行中的带上整个 live (保留它时恢复). 同 contract.py 的 _brief. */
    private fun brief(rec: JSONObject, isLive: Boolean): JSONObject {
        val terms = rec.optJSONArray("terms")?.strings() ?: emptyList()
        val rnd = (rec.optJSONArray("rand")?.strings() ?: emptyList()).toSet()
        val m = terms.filter { it in BY_ID && it !in rnd }
        val lv = rec.optInt("level", 0).takeIf { it > 0 } ?: (m.sumOf { BY_ID[it]!!.level } + comboLevel(m))
        val out = JSONObject().put("id", rec.opt("id")?.toString() ?: "").put("start", rec.optString("start"))
            .put("end", rec.optString("end")).put("level", lv).put("terms", JSONArray(terms))
            .put("result", if (isLive) "" else rec.optString("result"))
        if (isLive) out.put("live", JSONObject(rec.toString()))
        return out
    }

    private fun overlaps(a: JSONObject, b: JSONObject): Boolean {
        val sa = parseIso(a.optString("start")) ?: return false
        val ea = parseIso(a.optString("end")) ?: return false
        val sb = parseIso(b.optString("start")) ?: return false
        val eb = parseIso(b.optString("end")) ?: return false
        return sa.isBefore(eb) && sb.isBefore(ea)
    }

    private fun addConflict(mine: JSONObject, theirs: JSONObject) {
        val ids = setOf(mine.optString("id"), theirs.optString("id"))
        if (ids.size < 2 || ids.any { it in voided }) return
        if (conflicts.any { setOf(it.first.optString("id"), it.second.optString("id")) == ids }) return
        conflicts.add(mine to theirs)
    }

    /** 用户选了留下 keepId: 另一个作废 (进行中的直接结束, 不给奖励; 记录里删掉), 留下的要是被盖掉的进行中合约就恢复它.
     *  已经给出的休息时间不收回. 返回有没有处理. 同 contract.py 的 resolve_conflict. */
    fun resolveConflict(keepId: String): Boolean {
        val hit = conflicts.firstOrNull { keepId == it.first.optString("id") || keepId == it.second.optString("id") } ?: return false
        val keep = if (hit.first.optString("id") == keepId) hit.first else hit.second
        val drop = if (keep === hit.first) hit.second else hit.first
        voided.add(drop.optString("id"))
        applyVoids()
        val kept = keep.optJSONObject("live")
        if (kept != null && !active && history.none { it.opt("id")?.toString() == keepId }) {
            live = JSONObject(kept.toString())       // 留下的是被同步盖掉的那个进行中合约: 恢复 (之后随同步)
            live.put("terms", JSONArray(clean(live.optJSONArray("terms")?.strings() ?: emptyList())))
        }
        save()
        return true
    }

    /** 作废的合约: 进行中的结束 (不给奖励, 不留记录), 记录里删掉, 相关的冲突不用再问. */
    private fun applyVoids() {
        if (active && live.opt("id")?.toString() in voided) {
            live = JSONObject().put("state", "none").put("owner", live.optString("owner"))
            watch.clear()
        }
        history.removeAll { it.opt("id")?.toString() in voided }
        conflicts.removeAll { it.first.optString("id") in voided || it.second.optString("id") in voided }
    }

    /** 同步来的改动. 进行中的合约: 后改的覆盖先改的; 记录: 合并 (按 id).
     *  两个不同的合约时间重叠 (进行中的被另一个盖掉, 或者送来的记录和本机的重叠): 记下冲突, 让用户选留哪个 (15.5). */
    /** 同一个合约的进行中状态整个按"后改的"覆盖: 别的设备几乎同时改了别的东西时, 本机刚记下的违反 (例如整点记录超时)
     *  会被盖掉, 目标生命值就像没扣. 违反次数只增不减, 算过的记录格 / 另外封锁的格子只增不删: 取两边的并. 同 contract.py 的 _keep_counts. */
    private fun keepCounts(mine: JSONObject, new: JSONObject): JSONObject {
        if (mine.optString("state") != "active" || new.optString("state") != "active" ||
            mine.opt("id")?.toString() != new.opt("id")?.toString()) return new
        new.put("violations", maxOf(mine.optInt("violations"), new.optInt("violations")))
        val hl = ((new.optJSONArray("hl")?.strings() ?: emptyList()) + (mine.optJSONArray("hl")?.strings() ?: emptyList())).toSortedSet()
        new.put("hl", JSONArray(hl.toList()))
        val restH = ((new.optJSONArray("rest_h")?.strings() ?: emptyList()) + (mine.optJSONArray("rest_h")?.strings() ?: emptyList())).toSortedSet()
        if (restH.isNotEmpty()) new.put("rest_h", JSONArray(restH.toList()))
        val fineH = ((new.optJSONArray("fine_h")?.strings() ?: emptyList()) + (mine.optJSONArray("fine_h")?.strings() ?: emptyList())).toSortedSet()
        if (fineH.isNotEmpty()) new.put("fine_h", JSONArray(fineH.toList()))
        val locks = (new.optJSONArray("seals") ?: JSONArray()).let { JSONArray(it.toString()) }
        val have = (0 until locks.length()).map { locks.optJSONArray(it)?.toString() }.toMutableSet()
        val mineLocks = mine.optJSONArray("seals") ?: JSONArray()
        for (i in 0 until mineLocks.length()) {
            val v = mineLocks.optJSONArray(i) ?: continue
            if (have.add(v.toString())) locks.put(JSONArray(v.toString()))
        }
        if (locks.length() > 0) new.put("seals", locks)
        keepTally(mine.optJSONObject("tally"), new.optJSONObject("tally"))?.let { new.put("tally", it) }
        return new
    }

    /** 计数 (tally) 的合并: 同一个钟点每台设备取大的, 用掉的取大的; 不同钟点取后面的. */
    private fun keepTally(a: JSONObject?, b: JSONObject?): JSONObject? {
        if (a == null && b == null) return null
        val out = JSONObject()
        val kinds = (a?.keys()?.asSequence()?.toList() ?: emptyList()) + (b?.keys()?.asSequence()?.toList() ?: emptyList())
        for (kind in kinds.toSet()) {
            val x = a?.optJSONObject(kind)
            val y = b?.optJSONObject(kind)
            if (x == null || y == null || x.optString("h") != y.optString("h")) {
                out.put(kind, listOfNotNull(x, y).maxByOrNull { it.optString("h") })
                continue
            }
            val n = JSONObject((x.optJSONObject("n") ?: JSONObject()).toString())
            val yn = y.optJSONObject("n") ?: JSONObject()
            for (dev in yn.keys()) n.put(dev, maxOf(n.optInt(dev), yn.optInt(dev)))
            out.put(kind, JSONObject().put("h", x.optString("h")).put("n", n).put("used", maxOf(x.optInt("used"), y.optInt("used"))))
        }
        return out
    }

    fun merge(changes: Map<String, Any?>) {
        for ((k, v) in changes) if (k.startsWith("void:") && v != null && v != JSONObject.NULL) voided.add(k.removePrefix("void:"))
        val incoming = (changes["history"] as? JSONArray)?.objects() ?: emptyList()
        val ended = (incoming.map { it.opt("id")?.toString() } + history.map { it.opt("id")?.toString() }).toSet()
        // 本机这个合约在别的设备上已经结束了 (送来的记录里有它): 正常切换, 不算冲突
        val mineLive = if (active && live.opt("id")?.toString() !in ended) brief(live, true) else null
        (changes["live"] as? JSONObject)?.let { l ->
            val gone = l.optString("state") == "active" && l.opt("id")?.toString() in voided   // 已经作废的又被送回来: 不收
            if (!gone && l.optString("state") in setOf("active", "none") && l.toString() != live.toString()) {
                if (mineLive != null && l.optString("state") == "active" && l.opt("id")?.toString() != mineLive.optString("id"))
                    addConflict(mineLive, brief(l, true))
                live = keepCounts(live, JSONObject(l.toString()))
                if (active) live.put("terms", JSONArray(clean(live.optJSONArray("terms")?.strings() ?: emptyList())))
            }
        }
        if (incoming.isNotEmpty()) {
            val have = history.map { it.opt("id")?.toString() }.toMutableSet()
            val local = history.map { brief(it, false) } + listOfNotNull(mineLive)
            for (h in incoming) {
                val id = h.opt("id")?.toString()
                if (h.has("start") && id !in have && id !in voided) {
                    for (loc in local) if (loc.optString("id") != id && overlaps(loc, h)) addConflict(loc, brief(h, false))
                    history.add(JSONObject(h.toString()))
                    have.add(id)
                }
            }
        }
        applyVoids()
        save()
    }
}

/** 合约结束的结果 → 显示的文字 (中文原文, 由 tr 翻译). */
fun contractResult(result: String): String = when (result) {
    "completed" -> "完成"
    // 手动提前结束是"行动终止"; 被动结束 (违反 / 空闲 / 设备离线) 是"行动失败"
    "failed" -> "行动失败: 目标生命值归零"
    "idle" -> "行动失败: 空闲超过 15 分钟"
    "offline" -> "行动失败: 设备离线超过 15 分钟"
    "abandoned" -> "行动终止"
    else -> ""
}
