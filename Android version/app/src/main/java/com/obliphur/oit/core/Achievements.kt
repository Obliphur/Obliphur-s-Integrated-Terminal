package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/** 一个成就. 名字是英文的不翻译 (中文界面和英文界面都一样). note: 作者留下的文字 (达成后显示在下方). */
data class Achievement(val id: String, val name: String, val text: String, val hidden: Boolean = false, val note: String = "")

/** 判定用的数据. study: {日期: 小时} (所有设备合计); hours: {日期: {小时: 内容}}. */
class AchFacts(
    val now: LocalDateTime, val first: LocalDateTime, val inSetup: Boolean,
    val study: Map<String, Double>, val hours: Map<String, Map<String, String>>,
    /** 结束了的合约 (Contract.history). */
    val contracts: List<JSONObject> = emptyList(),
    /** 积攒的休息时间 (秒). */
    val carry: Double = 0.0,
)

/**
 * 成就 (MECHANICS 17, 同桌面版 achievements.py): 条件判定和存档 achievements.json.
 * 不显示进度; 触发条件只写在这里, 不显示在界面上.
 */
class AchievementStore(private val file: File, guessFirst: () -> LocalDateTime) {
    companion object {
        /** "登顶": 完成危机等级 (结束时) 不低于这个的合约. */
        const val SUMMIT_LEVEL = 38
        /** "仓鼠": 积攒的休息时间达到 3 小时. */
        const val HAMSTER_SECONDS = 3 * 3600
        /** "毋畏天灾": 同一周 (周一 0 点起) 完成的合约数. */
        const val WEEK_CONTRACTS = 7
        /** "月度杰出主管": 某一个月的学习时长合计. */
        const val MONTH_HOURS = 240.0
        val ALL = listOf(
            Achievement("awake", "苏醒", "Hello World"),
            Achievement("day1", "新晋主管", "你已经度过了与OIT相伴的第一天"),
            Achievement("setup_done", "正式主管", "你完成了试用期"),
            Achievement("day7", "第七天", "你已经在专注条件下完成了一周的工作."),
            Achievement("day14", "半月同行", "两周过去,节奏已经刻进了日常."),
            Achievement("day30", "优秀主管", "你在OIT的陪伴下完成了一个月的工作"),
            Achievement("day50", "半百之约", "五十天了,你依然坐在这张控制台前."),
            Achievement("day100", "百日的思索与决策", "一百天以来,您不断战斗着"),
            Achievement("day180", "半载守望", "半年光阴流转,而你的专注未曾停歇."),
            Achievement("day365", "一年的鏖战与守望", "一年以来,您的战斗不曾终止,也将继续."),
            Achievement("day500", "五百日纪元", "五百个日夜,足以把习惯锻造成本能.", hidden = true),
            Achievement("day1000", "千日传奇", "一千天.你已经是这台终端真正的传奇.", hidden = true),
            // ---- 单日与累计专注 ----
            Achievement("study1", "初次启航", "你第一次在一天内学习了1h,千里之行始于足下."),
            Achievement("study4", "专注", "你第一次在一天内学习了4h."),
            Achievement("study6", "渐入佳境", "你在一天内学习了6h,专注力已经稳稳在线."),
            Achievement("study8", "高效专注", "你在一天内学习了8h,是一个相对比较长的时间."),
            Achievement("study10", "十小时战线", "单日专注突破10h,今天的你火力全开."),
            Achievement("study12", "overload", "你在一天内学习了12h.这真的是人类可以做到的吗?", hidden = true),
            Achievement("study14", "Limit Break", "你在一天内学习了14h.请立刻去休息,这是主管的命令!", hidden = true),
            Achievement("total10", "小试牛刀", "累计专注满10h,引擎预热完毕."),
            Achievement("total50", "五十小时碑", "累计专注满50h,量变正在悄然发生."),
            Achievement("total100", "百时殿堂", "累计专注突破100h!你已经迈过了第一道大关."),
            Achievement("total500", "五百小时大师", "累计专注500h,时间的复利已经站在你这边."),
            Achievement("total1000", "千时宗师", "累计专注1000h.向你致敬,真正的时间主宰.", hidden = true),
            // ---- 连胜、周月与勤勉 ----
            Achievement("streak3", "三日连胜", "连续3天每天专注至少2h,好状态要保持住."),
            Achievement("streak7", "七日不熄", "连续7天每天专注至少2h,一整周都没掉链子!"),
            Achievement("streak14", "双周连贯", "连续14天每天专注至少2h,自律成了你的呼吸."),
            Achievement("streak30", "满月连击", "连续30天每天专注至少2h,无懈可击的坚持.", hidden = true),
            Achievement("week30", "充实一周", "同一周内累计专注30h,这周过得相当扎实."),
            Achievement("week50", "高压周报", "同一周内累计专注50h,你的周报一定闪闪发光.", hidden = true),
            Achievement("month100", "百时月度", "单月累计专注100h,稳扎稳打的一个月."),
            Achievement("month240", "月度杰出主管", "你在一个月内每天的平均专注时长超过8h,congratulations!", hidden = true),
            Achievement("active_days30", "三十日耕耘", "累计有30天留下专注足迹,日积月累的力量."),
            // ---- 危机合约 ----
            Achievement("duel1", "第一次对决", "你完成了第一次危机合约"),
            Achievement("contract5", "合约常客", "累计完成5次危机合约,你已经摸清了门道."),
            Achievement("contract15", "百战老兵", "累计完成15次危机合约,风浪于你已是常态."),
            Achievement("contract50", "天灾克星", "累计完成50次危机合约,没有危机能拦住你.", hidden = true),
            Achievement("calamity7", "毋畏天灾", "你在一周内总共完成了7次危机合约"),
            Achievement("contract_lv10", "十级试炼", "完成了危机等级10及以上的合约,真正的挑战才刚开始."),
            Achievement("contract_lv18", "旧约镀层", "完成了危机等级18及以上的合约!这枚镀层实至名归."),
            Achievement("contract_lv25", "深渊行者", "完成了危机等级25及以上的合约,常人望尘莫及的高度.", hidden = true),
            Achievement("summit", "登顶", "我们是冠军!", hidden = true),
            Achievement("contract_flawless", "完美行动", "零违规完成一次危机合约,干净利落!"),
            Achievement("contract_uncut", "寸步不让", "未削减任何词条,以原始等级完成危机等级10及以上合约."),
            Achievement("contract_streak3", "三连凯旋", "连续完成3次危机合约且中途没有失败."),
            Achievement("contract_comeback", "绝境翻盘", "在一次合约失败后,下一次立刻成功拿下!", hidden = true),
            // ---- 整点记录与作息 ----
            Achievement("log_day1", "时光书记官", "第一次在整点记录下自己的一小时."),
            Achievement("log_day7", "周记达成", "累计7天留下过整点活动记录."),
            Achievement("log_day30", "月度档案员", "累计30天留下过整点活动记录,你把日子过成了档案."),
            Achievement("full_day24", "全天候档案", "某一天24个小时全部都有整点记录,滴水不漏!"),
            Achievement("multitask_hour", "多线程人类", "在同一个小时里同时记录了3项以上活动."),
            Achievement("variety10", "多彩人生", "累计记录过10种不同的整点活动."),
            Achievement("sleep10", "冬眠", "睡了10h以上..."),
            Achievement("sleep12", "深度冬眠", "一天内睡了12h以上,看来是真的累坏了...", hidden = true),
            // ---- 休息囤积与特殊时刻 ----
            Achievement("hamster1", "小松鼠", "积攒了1小时的休息时间,留着慢慢享用吧."),
            Achievement("hamster", "仓鼠", "你奇迹般地攒够了三个小时的休息.", hidden = true),
            Achievement("hamster5", "时间银行家", "积攒了5小时的休息时间!你到底攒了多久?", hidden = true),
            Achievement("night_owl", "守夜人", "在凌晨2点到5点之间依然点亮着终端.", hidden = true),
            Achievement("early_bird", "晨光序曲", "在清晨5点到7点之间开启了新的一天."),
            Achievement("weekend_warrior", "周末不打烊", "在周六或周日单日专注达到6h,假期也在悄悄变强."),
            Achievement("new_year_focus", "岁首明灯", "在1月1日留下了专注记录,新年第一天就元气满满!", hidden = true),
        )
        val BY_ID = ALL.associateBy { it.id }
        val LOG_FILES = listOf("settings_changes.log", "net_requests.log", "window_guard.log")

        fun isEnglish(s: String) = s.all { it.code < 128 }
        fun name(a: Achievement) = if (isEnglish(a.name)) a.name else tr(a.name)
        fun text(a: Achievement) = if (isEnglish(a.text)) a.text else tr(a.text)

        /** 一天的整点记录里 Sleeping 一共占了几小时 (一小时多项活动时均分, 不分大小写). */
        fun sleepHours(day: Map<String, String>): Double = day.values.sumOf { t ->
            val items = splitItems(t)
            if (items.isEmpty()) 0.0 else items.count { it.lowercase() == "sleeping" || it == "睡眠" }.toDouble() / items.size
        }

        /** 按日期算, 在 00:00 达成: 第一次启动那天之后的第 days 个 00:00. */
        private fun since(days: Long): (AchFacts) -> Boolean =
            { f -> ChronoUnit.DAYS.between(f.first.toLocalDate(), f.now.toLocalDate()) >= days }

        private fun study(h: Double): (AchFacts) -> Boolean = { f -> f.study.values.any { it >= h - 1e-6 } }

        private fun sleep(h: Double): (AchFacts) -> Boolean = { f -> f.hours.values.any { sleepHours(it) >= h - 1e-6 } }

        private fun completed(f: AchFacts) = f.contracts.filter { it.optString("result") == "completed" }

        /** 同一周 (周一 0 点到周日 24 点, 按结束时刻) 完成了 WEEK_CONTRACTS 个合约. */
        private fun weekContracts(f: AchFacts): Boolean = completed(f).mapNotNull { parseIso(it.optString("end")) }
            .groupingBy { it.get(java.time.temporal.IsoFields.WEEK_BASED_YEAR) * 100 + it.get(java.time.temporal.IsoFields.WEEK_OF_WEEK_BASED_YEAR) }
            .eachCount().values.any { it >= WEEK_CONTRACTS }

        private fun parseDay(ds: String): java.time.LocalDate? =
            runCatching { java.time.LocalDate.parse(ds.take(10)) }.getOrNull()

        private fun totalStudy(h: Double): (AchFacts) -> Boolean =
            { f -> f.study.values.sum() >= h - 1e-6 }

        /** 连续 days 个自然日每天专注至少 minHours 小时. */
        private fun studyStreak(days: Int, minHours: Double = 2.0): (AchFacts) -> Boolean = { f ->
            val valid = f.study.entries.filter { it.value >= minHours - 1e-6 }
                .mapNotNull { parseDay(it.key) }.distinct().sorted()
            var run = 0
            var prev: java.time.LocalDate? = null
            var ok = false
            for (d in valid) {
                run = if (prev != null && ChronoUnit.DAYS.between(prev, d) == 1L) run + 1 else 1
                if (run >= days) { ok = true; break }
                prev = d
            }
            ok
        }

        /** 同一周 (ISO 周) 学习时长合计达到 h. */
        private fun weekStudy(h: Double): (AchFacts) -> Boolean = { f ->
            val weeks = mutableMapOf<Int, Double>()
            for ((ds, v) in f.study) {
                val d = parseDay(ds) ?: continue
                val key = d.get(java.time.temporal.IsoFields.WEEK_BASED_YEAR) * 100 +
                    d.get(java.time.temporal.IsoFields.WEEK_OF_WEEK_BASED_YEAR)
                weeks[key] = (weeks[key] ?: 0.0) + v
            }
            weeks.values.any { it >= h - 1e-6 }
        }

        /** 某一个月的学习时长合计达到 h (所有设备合计). */
        private fun monthStudy(h: Double): (AchFacts) -> Boolean = { f ->
            f.study.entries.groupBy { it.key.take(7) }.values.any { days -> days.sumOf { it.value } >= h - 1e-6 }
        }

        private fun contractLevel(lv: Int): (AchFacts) -> Boolean =
            { f -> f.contracts.any { it.optString("result") == "completed" && it.optInt("level") >= lv } }

        private fun contractCount(n: Int): (AchFacts) -> Boolean =
            { f -> completed(f).size >= n }

        private fun sortedContracts(f: AchFacts) = f.contracts.sortedBy { it.optString("end") }

        /** 按结束时刻排序的合约历史中, 连续完成 n 次且中途无失败. */
        private fun contractStreak(n: Int): (AchFacts) -> Boolean = { f ->
            var run = 0
            var ok = false
            for (h in sortedContracts(f)) {
                if (h.optString("result") == "completed") {
                    run += 1
                    if (run >= n) { ok = true; break }
                } else {
                    run = 0
                }
            }
            ok
        }

        /** 在一次合约失败后, 下一次立刻完成. */
        private fun contractComeback(f: AchFacts): Boolean {
            var prevFailed = false
            for (h in sortedContracts(f)) {
                val res = h.optString("result")
                if (prevFailed && res == "completed") return true
                prevFailed = (res == "failed")
            }
            return false
        }

        /** 未削减任何词条, 以原始等级完成危机等级 10 及以上合约. */
        private fun contractUncut(f: AchFacts): Boolean = completed(f).any { h ->
            val lv = h.optInt("level")
            val orig = if (h.has("orig_level") && !h.isNull("orig_level")) h.optInt("orig_level") else lv
            val cut = h.optJSONObject("cut")
            lv >= 10 && orig >= 10 && (cut == null || cut.length() == 0)
        }

        private fun loggedDays(f: AchFacts): Int = f.hours.values.count { day -> day.values.any { splitItems(it).isNotEmpty() } }

        private fun fullDay24(f: AchFacts): Boolean = f.hours.values.any { day ->
            (0 until 24).all { h -> splitItems(day["$h"] ?: "").isNotEmpty() }
        }

        private fun multitaskHour(f: AchFacts): Boolean = f.hours.values.any { day ->
            day.values.any { splitItems(it).size >= 3 }
        }

        private fun activityVariety(f: AchFacts): Int {
            val seen = mutableSetOf<String>()
            for (day in f.hours.values) {
                for (t in day.values) {
                    for (it in splitItems(t)) seen.add(it.lowercase())
                }
            }
            return seen.size
        }

        private fun weekendStudy(h: Double): (AchFacts) -> Boolean = { f ->
            f.study.entries.any { (ds, v) ->
                if (v < h - 1e-6) false else parseDay(ds)?.dayOfWeek?.value?.let { it >= 6 } == true
            }
        }

        private fun newYearFocus(f: AchFacts): Boolean = f.study.entries.any { (ds, v) ->
            ds.length >= 10 && ds.substring(5, 10) == "01-01" && v >= 1.0 - 1e-6
        }

        val CHECKS: Map<String, (AchFacts) -> Boolean> = mapOf(
            "awake" to { _ -> true },
            "day1" to since(1),
            "setup_done" to { f -> !f.inSetup },
            "day7" to since(7),
            "day14" to since(14),
            "day30" to since(30),
            "day50" to since(50),
            "day100" to since(100),
            "day180" to since(180),
            "day365" to since(365),
            "day500" to since(500),
            "day1000" to since(1000),
            "study1" to study(1.0),
            "study4" to study(4.0),
            "study6" to study(6.0),
            "study8" to study(8.0),
            "study10" to study(10.0),
            "study12" to study(12.0),
            "study14" to study(14.0),
            "total10" to totalStudy(10.0),
            "total50" to totalStudy(50.0),
            "total100" to totalStudy(100.0),
            "total500" to totalStudy(500.0),
            "total1000" to totalStudy(1000.0),
            "streak3" to studyStreak(3, 2.0),
            "streak7" to studyStreak(7, 2.0),
            "streak14" to studyStreak(14, 2.0),
            "streak30" to studyStreak(30, 2.0),
            "week30" to weekStudy(30.0),
            "week50" to weekStudy(50.0),
            "month100" to monthStudy(100.0),
            "month240" to monthStudy(MONTH_HOURS),
            "active_days30" to { f -> f.study.values.count { it > 1e-6 } >= 30 },
            "duel1" to contractCount(1),
            "contract5" to contractCount(5),
            "contract15" to contractCount(15),
            "contract50" to contractCount(50),
            "calamity7" to ::weekContracts,
            "contract_lv10" to contractLevel(10),
            "contract_lv18" to contractLevel(18),
            "contract_lv25" to contractLevel(25),
            // 完成了危机等级 38 及以上的合约 (按结算时的等级, MECHANICS 18)
            "summit" to contractLevel(SUMMIT_LEVEL),
            "contract_flawless" to { f -> f.contracts.any { it.optString("result") == "completed" && it.optInt("violations", 0) == 0 } },
            "contract_uncut" to ::contractUncut,
            "contract_streak3" to contractStreak(3),
            "contract_comeback" to ::contractComeback,
            "log_day1" to { f -> loggedDays(f) >= 1 },
            "log_day7" to { f -> loggedDays(f) >= 7 },
            "log_day30" to { f -> loggedDays(f) >= 30 },
            "full_day24" to ::fullDay24,
            "multitask_hour" to ::multitaskHour,
            "variety10" to { f -> activityVariety(f) >= 10 },
            "sleep10" to sleep(10.0),
            "sleep12" to sleep(12.0),
            "hamster1" to { f -> f.carry >= 3600.0 },
            "hamster" to { f -> f.carry >= HAMSTER_SECONDS },
            "hamster5" to { f -> f.carry >= 5 * 3600.0 },
            "night_owl" to { f -> f.now.hour in 2 until 5 },
            "early_bird" to { f -> f.now.hour in 5 until 7 },
            "weekend_warrior" to weekendStudy(6.0),
            "new_year_focus" to ::newYearFocus,
        )

        /**
         * 第一次有成就存档时 (新安装, 或者从没有成就的旧版本升级上来) 估计第一次启动的时刻:
         * 配置期的开始, 第一次打开界面的记录, 只追加的流水里最早的一行, 最早一天的记录, 取最早的.
         */
        fun guessFirstLaunch(dir: File, setupUntil: LocalDateTime?, dayKeys: Collection<String>,
                             now: LocalDateTime = LocalDateTime.now()): LocalDateTime {
            val out = mutableListOf(now)
            setupUntil?.let { out.add(it.minusHours(Cfg.SETUP_HOURS)) }
            runCatching { out.add(LocalDateTime.parse(File(dir, "permissions_asked").readText().trim())) }
            for (name in LOG_FILES) runCatching {
                val line = File(dir, name).bufferedReader(Charsets.UTF_8).use { it.readLine() } ?: return@runCatching
                out.add(LocalDateTime.parse(line.take(19), Fmt.TS))
            }
            for (ds in dayKeys) runCatching { out.add(java.time.LocalDate.parse(ds.take(10)).atStartOfDay()) }
            return out.reduce { a, b -> if (b.isBefore(a)) b else a }
        }
    }

    var first: LocalDateTime
        private set
    /** id -> 达成时刻. */
    val unlocked = LinkedHashMap<String, LocalDateTime>()
    /** 达成提示还没被关掉的 (按达成顺序). */
    val unseen = mutableListOf<String>()
    /** 重置中: 不再写文件. */
    var blocked: () -> Boolean = { false }

    init {
        val o = Store.readObj(file)
        var f: LocalDateTime? = null
        if (o != null) {
            f = parseIso(o.strOrNull("first_launch"))
            o.optJSONObject("unlocked")?.let { u ->
                for (k in u.keys()) if (k in BY_ID) parseIso(u.optString(k))?.let { unlocked[k] = it }
            }
            o.optJSONArray("unseen")?.strings()?.filter { it in unlocked && it !in unseen }?.let { unseen.addAll(it) }
        }
        first = f ?: guessFirst()
        if (o == null || f == null) save()
    }

    fun save() {
        if (blocked()) return
        val u = JSONObject()
        for ((k, v) in unlocked) u.put(k, v.iso())
        Store.write(file, JSONObject().put("first_launch", first.iso()).put("unlocked", u).put("unseen", JSONArray(unseen)))
    }

    /** 按现在的数据判定一遍, 返回这次新达成的 id. */
    fun check(f: AchFacts): List<String> {
        val new = mutableListOf<String>()
        for (a in ALL) {
            if (a.id in unlocked) continue
            if (runCatching { CHECKS[a.id]!!(f) }.getOrDefault(false)) {
                unlocked[a.id] = f.now.withNano(0)
                unseen.add(a.id)
                new.add(a.id)
            }
        }
        if (new.isNotEmpty()) save()
        return new
    }

    /** 设备同步: 别的设备达成的也算本机达成 (达成时刻取最早的). 同步来的"删除"不理会. 返回本机新达成的 id. */
    fun merge(changes: Map<String, Any?>): List<String> {
        val new = mutableListOf<String>()
        var dirty = false
        for ((id, v) in changes) {
            val t = parseIso(v?.toString()) ?: continue
            if (id !in BY_ID) continue
            val cur = unlocked[id]
            if (cur == null) {
                unlocked[id] = t
                unseen.add(id)
                new.add(id)
                dirty = true
            } else if (t.isBefore(cur)) {
                unlocked[id] = t
                dirty = true
            }
        }
        if (dirty) save()
        return new
    }

    fun markSeen(id: String) {
        if (unseen.remove(id)) save()
    }

    /** 同步用的文档: {id: 达成时刻}. */
    fun doc(): Map<String, Any?> = unlocked.mapValues { it.value.iso() }
}
