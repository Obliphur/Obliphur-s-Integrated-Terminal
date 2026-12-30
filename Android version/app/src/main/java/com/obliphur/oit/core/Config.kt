package com.obliphur.oit.core

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import kotlin.math.ceil
import kotlin.math.ln

/** 不在设置页里的固定数值 (对应桌面版 config.py). 可调的数值见 Settings.kt. */
object Cfg {
    const val MUSIC_MAX_BYTES = 50 * 1024 * 1024
    const val MUSIC_MAX_EVENTS = 500000
    const val MUSIC_MIDI_INPUT_MAX_EVENTS = 250000
    const val MUSIC_CPU_THREADS = 2
    const val MUSIC_TRANSCRIBE_MAX_SECONDS = 600
    const val MUSIC_RENDER_VERSION = 1
    const val MUSIC_HUMANIZE_VERSION = 1
    const val MUSIC_HUMANIZE_DRIFT_MS = 12.0
    const val MUSIC_HUMANIZE_DRIFT_BEATS = 8.0
    const val MUSIC_HUMANIZE_GROUP_MS = 3.0
    const val MUSIC_HUMANIZE_FINGER_MS = 5.0
    const val MUSIC_HUMANIZE_RELEASE_MS = 8.0
    const val MUSIC_HUMANIZE_VELOCITY = 2.0
    const val MUSIC_HUMANIZE_SIGMA_LIMIT = 2.0
    const val MUSIC_HUMANIZE_IOI_FRACTION = 0.2
    const val MUSIC_HUMANIZE_RELEASE_FRACTION = 0.15
    const val COMM_SCENARIO_UNLOCK = 200
    const val COMM_SPLIT_INTERVAL_SECONDS = 5 // 分条续发固定等待时间（秒）
    const val COMM_UPSTREAM_RETRY_SECONDS = 60 // 上游流式错误后，沟通回复的重试间隔
    const val COMM_TOOL_ROUNDS = 6 // 单次沟通最多进行的查询 / 联合行动工具轮数
    const val COMM_COREAD_QUOTE_SECONDS = 30 * 60 // 共读申请引用的用户原话有效期
    const val COMM_COREAD_OFFER_SECONDS = 5 * 60 // 共读邀请展示后的有效期
    const val COMM_COREAD_ACTIVITY_SECONDS = 10 * 60 // 每次共读受限活动重叠的合计上限
    const val COMM_TENSION_MAX = 100
    const val COMM_TENSION_LOW = 50
    const val COMM_TENSION_CAP = 90
    const val COMM_TENSION_DAILY_RATE = 0.75
    const val COMM_CONDITION_KEEP_DAYS = 70 // 人设条件可查询的最长天数
    const val COMM_TENSION_GAIN_MAX = 40 // 人设可配置的单条件基础增量上限
    const val COMM_TENSION_GAIN_COOLDOWN_SECONDS = 2 * 60 * 60
    const val COMM_TENSION_GAIN_COOLDOWN_MAX_SECONDS = 4 * 60 * 60
    const val COMM_TENSION_CHAIN_SECONDS = 60 * 60 // 条件成功加值后刷新一小时的其他条件倍率窗口
    const val COMM_TENSION_CHAIN_RATE = 0.75
    const val COMM_TENSION_DAY_DECAY = 25
    const val COMM_TENSION_DECAY_SECONDS = 15 * 60
    const val COMM_TENSION_HIGH_DAY_DECAY = COMM_TENSION_DAY_DECAY * 0.3 // 未爆发的90+按低档衰减速度的0.3倍
    const val COMM_TENSION_RELEASE = 20
    const val COMM_SPECIAL_LURE_DELAY_SECONDS = 7 * 60 // 特殊空闲前七分钟无正向条件时主动挑起话题
    const val COMM_SPECIAL_MINUTES = 30 // 特殊空闲固定时长，前一循环的休息波动不得挤占
    const val COMM_REWARD_CARRY_PERCENT = 85 // 完成奖励填满循环后，剩余休息的结转百分比
    const val COMM_TENSION_BURST_GAIN_SECONDS = 24 * 60 * 60
    const val COMM_TENSION_BURST_GAIN_RATE = 0.5
    const val COMM_VALENCE_MAX = 100
    const val COMM_VALENCE_DAY_DECAY = 50
    const val COMM_VALENCE_COOLDOWN_SECONDS = COMM_TENSION_GAIN_COOLDOWN_SECONDS
    const val COMM_VALENCE_MESSAGE_SHIFT_MAX = 40
    const val COMM_OFFENSE_VALENCE_RATE_PENALTY = 0.2 // 每条未获原谅的冒犯降低正向效价增长倍率，下限为零
    const val COMM_OFFENSE_VALENCE_BASELINE_PENALTY = 10
    const val COMM_CLAUDIA_SLEEP_VALENCE_RISE_RATE = 0.5
    const val COMM_CLAUDIA_SLEEP_VALENCE_FALL_RATE = 0.2
    val COMM_TENSION_MORNING_HOURS = 6 until 12 // 爆发次日必定主动谈话的早间范围
    const val COMM_SHAME_TURNS = 2
    const val COMM_SHIFT_STEP_MINUTES = 15 // 日程起点平移量必须是该分钟数的整数倍
    val COMM_MESSAGE_MILESTONES = listOf(200, 400, 500, 1000) // 当前聊天已达到的消息数量门槛
    const val AI_VOICE_GAP = 1.0
    const val AI_VOICE_AUTO_COUNT = 10
    const val AI_VOICE_CLAUDIA_ID = "claudia1999"
    const val APP_NAME = "Obliphur's Integrated Terminal"

    const val APPLY_DELAY_HOURS = 48L
    const val SETUP_HOURS = 72L

    // 紧急借贷借掉明天额度的这个比例以上时: 提醒增加休息时间, 并让下一次修改每日联网额度免等待
    const val LOAN_WARN_SHARE = 0.5

    // 休息结束后迟迟不开始下一轮的提醒
    const val IDLE_NUDGE_FIRST = 5 * 60L
    const val IDLE_NUDGE_EVERY = 60 * 60L

    // 专注中的"还在吗"
    const val PAUSE_REWIND = 2.0
    const val FOCUS_CHECK_EVERY = 60 * 60.0
    const val FOCUS_CHECK_GRACE = 30 * 60.0
    const val FOCUS_CHECK_PENALTY = 0.3

    // 绑定的设备非关机离线累计超过这么多秒 (MECHANICS 15.4): 自动结束专注 (关机算在线, 不计)
    const val OFFLINE_FOCUS_END = 5 * 60.0

    // 专注状态写盘与恢复
    const val FOCUS_SAVE_EVERY = 4 * 60.0
    const val FOCUS_RESUME_GAP = 5 * 60.0
    /** 绑定了其他设备时 (MECHANICS 8.2): 专注中这么久写一次; OIT 被关掉超过 CLOSED_GAP 再打开, 共享的专注终止,
     *  关掉的这段记为空闲; 先等 CLOSED_DECIDE_WAIT 秒内的第一次同步, 看其他设备是不是已经结束了这段专注. */
    const val FOCUS_ALIVE_EVERY = 30.0
    const val CLOSED_GAP = 2 * 60.0
    const val CLOSED_DECIDE_WAIT = 60.0

    // 连点领取休息时间
    const val BONUS_BREAK_CLICKS = 10
    const val BONUS_BREAK_WINDOW = 60.0
    const val BONUS_BREAK_SECONDS = 30 * 60
    const val BONUS_BREAK_WEEKLY = 4 * 3600
    /** 本周剩余额度降到只剩最后 30 分钟时: 弹窗劝调休息时间倍率, 它的下一次修改免等待 (MECHANICS 6.5). */
    const val BONUS_TIRED_LEFT = 30 * 60
    /** 用户名最多几个字. */
    const val USERNAME_MAX = 24
    const val VIOLATION_KEEP = 15        // 违规记录只留最近这么多条 (MECHANICS 8.1)

    // 应用使用时间统计: 每隔这么多秒看一次前台应用
    const val APP_FOCUS_EVERY = 10.0

    const val WEEKDAY_KEYS_CSV = "QUOTA_MULT_MON,QUOTA_MULT_TUE,QUOTA_MULT_WED,QUOTA_MULT_THU,QUOTA_MULT_FRI,QUOTA_MULT_SAT,QUOTA_MULT_SUN"
    val WEEKDAY_KEYS = WEEKDAY_KEYS_CSV.split(",")

    fun weekdayKey(day: LocalDate): String = WEEKDAY_KEYS[day.dayOfWeek.value - 1]
    fun weekdayKey(d: DayOfWeek): String = WEEKDAY_KEYS[d.value - 1]

    // 睡觉时间 (设置 → 日常): 周一到周日各自可以改, 默认 23:00 (从 0:00 起的分钟数).
    // 睡觉时间之后 SLEEP_WINDOW 秒里第一次暂停休息: 弹提示, 那次休息的结转比例 +SLEEP_BREAK_BONUS;
    // 合约结束时间晚于"这次要睡的时间"时, 当天第一次按"开始行动"先弹一次确认 (MECHANICS 19).
    const val SLEEP_DEFAULT = 23 * 60
    const val SLEEP_WINDOW = 3 * 3600L
    const val SLEEP_BREAK_BONUS = 0.05
    const val SLEEP_KEYS_CSV = "SLEEP_MON,SLEEP_TUE,SLEEP_WED,SLEEP_THU,SLEEP_FRI,SLEEP_SAT,SLEEP_SUN"
    val SLEEP_KEYS = SLEEP_KEYS_CSV.split(",")

    fun sleepKey(day: LocalDate): String = SLEEP_KEYS[day.dayOfWeek.value - 1]
    fun sleepKey(d: DayOfWeek): String = SLEEP_KEYS[d.value - 1]

    // 指令 (Prescript) 空闲词条的概率提升时段 (设置 → 日常, 都市之意主题, MECHANICS 22.7).
    // 写法: "05:30-07:30,13:00-14:30" (逗号 / 分号 / 空格隔开; 结束写 24:00 表示到午夜; 结束比开始早表示跨零点); 空白 = 没有时段.
    val PRESCRIPT_WIN_KINDS = listOf("V", "VII", "VIII", "IX", "X", "XI")
    val PRESCRIPT_WIN_DEFAULTS = mapOf(
        "V" to "", "VII" to "05:30-07:30", "VIII" to "13:00-14:30,19:00-20:00",
        "IX" to "09:00-10:00,21:00-22:30", "X" to "23:00-24:00", "XI" to "11:00-12:00,20:00-21:00",
    )
    private val WIN_PART = Regex("^(\\d{1,2})(?::?(\\d{2}))?\\s*[-~–—到至]\\s*(\\d{1,2})(?::?(\\d{2}))?$")

    /** 时段文字 → [(起, 止)] (从 0:00 起的分钟数, 左闭右开, 止最大 1440; 跨零点的拆成两段). 写错了返回 null; 空白返回空列表. */
    fun parseWindows(text: String): List<Pair<Int, Int>>? {
        val out = ArrayList<Pair<Int, Int>>()
        for (part in text.trim().split(Regex("[,;，；、\\s]+"))) {
            if (part.isEmpty()) continue
            val m = WIN_PART.matchEntire(part) ?: return null
            val h1 = m.groupValues[1].toInt(); val m1 = m.groupValues[2].ifEmpty { "0" }.toInt()
            val h2 = m.groupValues[3].toInt(); val m2 = m.groupValues[4].ifEmpty { "0" }.toInt()
            if (m1 > 59 || m2 > 59 || h1 > 23 || h2 > 24 || (h2 == 24 && m2 != 0)) return null
            val a = h1 * 60 + m1
            val b = h2 * 60 + m2
            if (a == b) return null
            if (a < b) out.add(a to b) else { out.add(a to 1440); if (b > 0) out.add(0 to b) }
        }
        return out
    }

    /** 某个空闲词条的默认提升时段. */
    fun defaultWindows(kind: String): List<Pair<Int, Int>> = parseWindows(PRESCRIPT_WIN_DEFAULTS[kind] ?: "") ?: emptyList()

    /** 统计页的日志: 看过一次之后多少秒内不能再看 (MECHANICS 8.7). */
    const val JOURNAL_GAP = 2 * 3600.0

    // 行为模式 (设置 → 日常, MECHANICS 21): 第一次打开时可以选, 之后修改要等 24 × 7 小时.
    const val BEHAVIOR_CLOSED = "closed"
    const val BEHAVIOR_WORK = "work"
    const val BEHAVIOR_FREE = "free"
    val BEHAVIOR_MODES = listOf(BEHAVIOR_CLOSED, BEHAVIOR_WORK, BEHAVIOR_FREE)
    const val BEHAVIOR_DELAY_HOURS = 24 * 7L
    /** 整点记录在外出期间的自动填充 (固定, 不能改): 封闭式管理 → 上学, 工作 → 工作, 自由学习 → 外出; 其他时间 (封闭式管理 / 工作) → 休息. */
    val OUTING_TEXTS = mapOf(BEHAVIOR_CLOSED to "上学", BEHAVIOR_WORK to "工作", BEHAVIOR_FREE to "外出")
    const val REST_TEXT = "休息"
    // 每天最多记 10 小时; 7:00 ~ 睡觉时间 (SLEEP_*) 之内的部分按 80% 专注 / 20% 休息填充.
    const val OUTING_WINDOW_START = 7 * 60
    const val OUTING_DAILY_CAP = 10 * 3600.0
    const val OUTING_FOCUS_SHARE = 0.8
    // 外出结束: 被记录的小时数 × 6 分钟, 最多 3 小时.
    const val OUTING_REST_PER_HOUR = 6 * 60.0
    const val OUTING_REST_MAX = 3 * 3600
    // 外出期间: 当天的联网额度 ×0.2, 联网冷静期 ×0.3.
    const val OUTING_QUOTA_FACTOR = 0.2
    const val OUTING_COOLDOWN_FACTOR = 0.3
    const val OUTING_MAX_HOURS = 24 * 7
}

/** 建议休息时长整体乘它 (MECHANICS 6.2, 同 config.REST_GAIN). */
const val REST_GAIN = 1.24

/** 建议休息时长 F(t), t 与结果都以分钟计 (MECHANICS 6.2). */
fun computeF(t: Double): Double = REST_GAIN * when {
    t <= 15.0 -> t / 6.0
    t < 150.0 -> (7.0 / 14850.0) * t * t + (407.0 / 1485.0) * t - (170.0 / 99.0)
    else -> 50.0 + (5.0 / ln(1.2)) * ln(t / 150.0)
}

fun fmtHm(sec: Double): String {
    val s = maxOf(0L, sec.toLong())
    return "${s / 3600}h %02dm".format((s % 3600) / 60)
}

fun fmtMs(sec: Double): String {
    val s = maxOf(0L, ceil(sec).toLong())
    return "%02d:%02d".format(s / 60, s % 60)
}

/** 从 0:00 起的分钟数 → "HH:MM" (设置 → 日常 的睡觉时间). */
fun slotText(minutes: Any?): String {
    val raw = (minutes as? Number)?.toDouble() ?: return minutes?.toString() ?: ""
    val m = Math.round(raw).coerceIn(0L, (24 * 60 - 1).toLong()).toInt()
    return "%02d:%02d".format(m / 60, m % 60)
}

/** 填写框里的时间 → 分钟数. 认 "23:00" / "23：00" / "2300" / "23"; 认不出来时 null (stage 会拒绝). */
fun parseSlot(text: String): Int? {
    val t = text.trim().replace("：", ":").replace(" ", "")
    if (t.isEmpty()) return null
    val h: Int
    val m: Int
    if (t.contains(":")) {
        val head = t.substringBefore(":")
        val tail = t.substringAfter(":")
        if (head.isEmpty() || !head.all { it.isDigit() }) return null
        if (tail.isNotEmpty() && !tail.all { it.isDigit() }) return null
        h = head.toIntOrNull() ?: return null
        m = if (tail.isEmpty()) 0 else (tail.toIntOrNull() ?: return null)
    } else {
        if (!t.all { it.isDigit() }) return null
        if (t.length <= 2) {
            h = t.toIntOrNull() ?: return null
            m = 0
        } else {
            h = t.dropLast(2).toIntOrNull() ?: return null
            m = t.takeLast(2).toIntOrNull() ?: return null
        }
    }
    if (h !in 0..23 || m !in 0..59) return null
    return h * 60 + m
}

/** 某一天的睡觉时间: 从 0:00 起的分钟数 (设置 → 日常, MECHANICS 19). */
fun sleepMinutes(settings: Settings, day: LocalDate): Int =
    settings.num(Cfg.sleepKey(day)).toInt().coerceIn(0, 24 * 60 - 1)

fun sleepTimeOn(settings: Settings, day: LocalDate): LocalDateTime =
    day.atStartOfDay().plusMinutes(sleepMinutes(settings, day).toLong())

/** 现在之前最近的一次睡觉时刻; 凌晨还没睡时算的是昨天那次 (跨零点). */
fun lastSleep(settings: Settings, now: LocalDateTime): LocalDateTime {
    val t = sleepTimeOn(settings, now.toLocalDate())
    return if (!t.isAfter(now)) t else sleepTimeOn(settings, now.toLocalDate().minusDays(1))
}

/** 现在之后最近的一次睡觉时刻. */
fun nextSleep(settings: Settings, now: LocalDateTime): LocalDateTime {
    val t = sleepTimeOn(settings, now.toLocalDate())
    return if (t.isAfter(now)) t else sleepTimeOn(settings, now.toLocalDate().plusDays(1))
}

/** 去掉多余的 0, 最多 4 位小数 (同 Python 的 f"{round(x, 4):g}"). */
fun numText(x: Double): String {
    val r = Math.round(x * 10000.0) / 10000.0
    if (r == Math.floor(r) && kotlin.math.abs(r) < 1e15) return r.toLong().toString()
    return r.toBigDecimal().stripTrailingZeros().toPlainString()
}

fun f1(x: Double) = "%.1f".format(x)
fun f2(x: Double) = "%.2f".format(x)

object Fmt {
    val DAY: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd")
    val HM: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")
    val MDHM: DateTimeFormatter = DateTimeFormatter.ofPattern("MM-dd HH:mm")
    val YMDHM: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")
    val TS: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")
    val ISO: DateTimeFormatter = DateTimeFormatter.ISO_LOCAL_DATE_TIME
}

fun LocalDate.key(): String = format(Fmt.DAY)
fun LocalDateTime.iso(): String = withNano(0).format(Fmt.ISO)
fun parseIso(text: String?): LocalDateTime? =
    try { if (text.isNullOrBlank()) null else LocalDateTime.parse(text) } catch (e: Exception) { null }
fun LocalDateTime.floorHour(): LocalDateTime = withMinute(0).withSecond(0).withNano(0)
fun LocalDateTime.floorDay(): LocalDateTime = toLocalDate().atStartOfDay()
fun secondsBetween(a: LocalDateTime, b: LocalDateTime): Double =
    java.time.Duration.between(a, b).toMillis() / 1000.0
fun LocalDateTime.plusSec(s: Double): LocalDateTime = plusNanos((s * 1e9).toLong())

/** (本月, 上月) 的 'YYYY-MM' 前缀; 数据只保留这两个月. */
fun monthPrefixes(now: LocalDate = LocalDate.now()): Pair<String, String> {
    val last = now.minusMonths(1)
    return "%d-%02d".format(now.year, now.monthValue) to "%d-%02d".format(last.year, last.monthValue)
}

/** 一个小时 / 一次申请的多项活动用 / 连接, 如 '学习/吃饭'. */
fun splitItems(text: String?): List<String> =
    (text ?: "").replace("／", "/").split("/").map { it.trim() }.filter { it.isNotEmpty() }

/** [(文本, 秒)] → {活动: 秒}; 按 / 拆分均分, 同名 (忽略大小写) 合并. */
fun tallyItems(pairs: Iterable<Pair<String, Double>>): Map<String, Double> {
    val totals = LinkedHashMap<String, Double>()
    val names = HashMap<String, String>()
    for ((text, secs) in pairs) {
        val items = splitItems(I18n.autoNamesIn(text))      // 睡眠 / Sleeping 这类默认内容合并成一项
        if (items.isEmpty() || secs <= 0) continue
        val share = secs / items.size
        for (item in items) {
            val k = item.lowercase()
            names.putIfAbsent(k, item)
            totals[k] = (totals[k] ?: 0.0) + share
        }
    }
    return totals.entries.associate { names[it.key]!! to it.value }
}
