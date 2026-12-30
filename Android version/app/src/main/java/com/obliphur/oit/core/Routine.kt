package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.math.BigInteger
import java.security.MessageDigest
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/** 日程引擎 (1.0.355; 同桌面版 routine.py): 读 <人设>_templates.json 的编译结果, 按"持续时间"一项接一项地算出对方每天的日程, 并生成对方的 OIT 数据.
 *  每天的波动由 (人设 + 日期) 的 sha256 决定, 电脑和手机算出来一模一样. 所有数据实时算, 只给已经发生的部分; 算过的存下来 (RoutineStore). */

/** 日程里的一段 (绝对时间). kind = focus / rest / idle / sleep; loop = 第几个循环段生成的 (-1 没有); gap = 睡眠延迟留下的空档; n = 循环的每轮专注分钟. */
data class RtSeg(val kind: String, val start: LocalDateTime, val end: LocalDateTime, val label: String,
                 val loop: Int = -1, val gap: Boolean = false, val n: Double = 0.0, val fm: Double = 0.0,
                 val loopEnd: LocalDateTime? = null)

class RtItem(val isLoop: Boolean, val dur: Double, val label: String = "", val focus: Double = 0.0)

/** 列表 {} 里的一项: pct = null 没写概率 (平分剩下的); x = 写成 X% (随聊天变). */
class RtListItem(val name: String, val pct: Double?, val x: Boolean)

class RoutineSpec {
    var focusLabel = ""
    var start: Int? = null
    val items = ArrayList<RtItem>()
    val fluct = HashMap<String, Pair<Double, Double>>().apply { for (k in Routine.FLUCT_KEYS) put(k.first, 0.0 to 0.0) }
    val lists = LinkedHashMap<String, List<RtListItem>>()
    val base = HashSet<String>()
    var devices: List<String> = emptyList()
    val windows = HashMap<Int, String>()
    var diff = 20 to 30
    var skipTerms: List<String> = emptyList()
    var badTerms: List<String> = emptyList()
    internal val plans = java.util.concurrent.ConcurrentHashMap<String, List<RtSeg>>()
    internal val contractRest = java.util.concurrent.ConcurrentHashMap<Pair<LocalDate, String>, java.util.Optional<Pair<LocalDateTime, Long>>>()
    internal val restPlans = java.util.concurrent.ConcurrentHashMap<List<Any>, List<RtSeg>>()
    /** 起点平移 (1.0.402): (生效日期, 分钟) 按日期排, 从那一天起起点换成这个分钟数; 记在聊天状态里, 不改日程文件. */
    var shifts: List<Pair<LocalDate, Int>> = emptyList()
        private set
    var sleepDelays: List<Pair<LocalDate, Int>> = emptyList()
        private set
    fun ok() = start != null && items.isNotEmpty()

    /** d 这一天的初始起点 (从 0:00 起的分钟): 日程文件里写的, 被平移过的话是最近一次生效的平移 (生效日期 <= d). */
    fun startFor(d: LocalDate): Int {
        var s = start!!
        for ((day, m) in shifts) { if (!day.isAfter(d)) s = m else break }
        return s
    }

    /** 换一份起点平移记录; 变了就清掉算好的日程缓存. 返回变没变. 同 routine.Routine.set_shifts. */
    fun setShifts(v: List<Pair<LocalDate, Int>>): Boolean {
        val sh = v.sortedWith(compareBy({ it.first }, { it.second }))
        if (sh == shifts) return false
        shifts = sh
        plans.clear()
        restPlans.clear()
        return true
    }

    fun sleepDelayFor(d: LocalDate): Int = sleepDelays.firstOrNull { it.first == d }?.second?.coerceIn(0, 30) ?: 0
    fun setSleepDelays(v: List<Pair<LocalDate, Int>>): Boolean {
        val clean = v.map { it.first to it.second.coerceIn(0, 30) }.sortedBy { it.first }
        if (clean == sleepDelays) return false
        sleepDelays = clean
        plans.clear(); restPlans.clear()
        return true
    }
}

object Routine {
    const val KEEP_DAYS = 35
    const val KEEP_JOINT = 120
    const val SLEEP_CELL = "睡眠"                 // 睡着的整点记录格子的内容 (同 OIT 自己的整点记录)
    const val BACKFILL_DAYS = 7
    const val SYNC_MAX_DAYS = 14
    const val CHAT_FULL = 50.0
    const val CHAT_FULL_MSGS = 20
    const val BASE_FLUCT = 0.02
    const val NET_SHARE = 0.25
    const val NET_QUOTA_S = 2 * 3600.0
    const val CONTRACT_DAY_P = 0.3
    val FLUCT_KEYS = listOf("focus_start" to "下一个专注开始节点波动", "focus_end" to "下一个专注结束节点波动",
        "sleep_start" to "睡眠开始时间波动", "sleep_end" to "睡眠结束时间波动",
        "rest_end" to "循环末尾休息结束时间波动")        // 1.0.400: 每个循环最后那次休息比循环的结束晚多少分钟 (没写 = 不晚)

    private const val NUM = """(\d+(?:\.\d+)?)"""
    private const val UNIT = """(min|mins|分钟|h|hr|hrs|小时)"""
    private val DUR_RE = Regex("""^[ \t]*(?:[-*•][ \t]*)?$NUM[ \t]*$UNIT[ \t]*[:：][ \t]*(\S[^\n]*)$""", setOf(RegexOption.IGNORE_CASE, RegexOption.MULTILINE))
    private val LOOP_RE = Regex("""^[ \t]*(?:[-*•][ \t]*)?[\[［][ \t]*(?:循环|loop|cycle|repeat)[ \t]*$NUM[ \t]*$UNIT?[ \t]*[\]］][ \t]*(?:[\[［][ \t]*$NUM[ \t]*$UNIT?[ \t]*[\]］])?""",
        setOf(RegexOption.IGNORE_CASE, RegexOption.MULTILINE))
    private val START_RE = Regex("""初始起点[ \t]*[:：][ \t]*(\d{1,2})[:：](\d{2})""")
    private val FOCUS_RE = Regex("""^[ \t]*专注时段[ \t]*[:：][ \t]*(\S[^\n]*)$""", RegexOption.MULTILINE)
    private const val RANGE = """[\[［][ \t]*([+-]?\d+(?:\.\d+)?)[ \t]*[,，~～][ \t]*([+-]?\d+(?:\.\d+)?)[ \t]*[\]］]"""
    private val LIST_RE = Regex("""^[ \t]*(?:[-*•][ \t]*)?([^\n{}]+?)[ \t]*[:：][ \t]*[{｛]([^{}｛｝\n]*)[}｝][ \t]*(\([ \t]*基准数据[ \t]*\)|（[ \t]*基准数据[ \t]*）)?""", RegexOption.MULTILINE)
    private val DEV_WIN_RE = Regex("""^设备[-－](\d+)[ \t]*[:：][ \t]*窗口使用时间$""")
    private val ITEM_RE = Regex("""^[ \t]*(X|x|\d+(?:\.\d+)?)[ \t]*[%％][ \t]*[:：][ \t]*(\S.*)$""")
    private val DIFF_RE = Regex("""合约记录难度[ \t]*[:：][ \t]*$RANGE""")

    // ══════════════ 确定性随机 ══════════════
    fun u01(key: String): Double {
        val h = MessageDigest.getInstance("SHA-256").digest(key.toByteArray(Charsets.UTF_8))
        return BigInteger(1, h.copyOf(8)).toDouble() / 18446744073709551616.0
    }

    /** [lo, hi] 里的整数 (两端都可能取到). */
    fun rint(key: String, lo0: Double, hi0: Double): Int {
        val a = Math.rint(minOf(lo0, hi0)).toInt()
        val b = Math.rint(maxOf(lo0, hi0)).toInt()
        return a + minOf(b - a, (u01(key) * (b - a + 1)).toInt())
    }

    // ══════════════ 解析 ══════════════
    private fun minutes(v: Double, unit: String): Double {
        val u = unit.ifEmpty { "min" }.lowercase()
        return v * (if (u.startsWith("h") || u == "小时") 60.0 else 1.0)
    }

    fun parseList(body: String): List<RtListItem> {
        val out = ArrayList<RtListItem>()
        for (raw0 in body.split(',', '，')) {
            val raw = raw0.trim()
            if (raw.isEmpty()) continue
            val m = ITEM_RE.find(raw)
            if (m != null) {
                val x = m.groupValues[1] == "X" || m.groupValues[1] == "x"
                out.add(RtListItem(m.groupValues[2].trim(), if (x) null else m.groupValues[1].toDouble(), x))
            } else out.add(RtListItem(raw, null, false))
        }
        return out
    }

    /** 没写概率的项按其他项剩下的概率平分 (规则 IV). xValue: 写成 X% 的项此刻的概率. → (名字, 概率%). */
    fun resolveList(items: List<RtListItem>, xValue: Double? = null): List<Pair<String, Double>> {
        val fixed = items.filter { it.x || it.pct != null }.sumOf { if (it.x) (xValue ?: 0.0) else (it.pct ?: 0.0) }
        val free = items.count { !it.x && it.pct == null }
        val share = if (free > 0) maxOf(0.0, 100.0 - fixed) / free else 0.0
        return items.map { it.name to maxOf(0.0, if (it.x) (xValue ?: 0.0) else (it.pct ?: share)) }
    }

    fun parse(text0: String): RoutineSpec? {
        val text = text0.replace("\r\n", "\n")
        val r = RoutineSpec()
        START_RE.find(text)?.let { m ->
            val h = m.groupValues[1].toInt(); val mi = m.groupValues[2].toInt()
            if (h < 24 && mi < 60) r.start = h * 60 + mi
        }
        r.focusLabel = FOCUS_RE.find(text)?.groupValues?.get(1)?.trim() ?: ""
        val pos = ArrayList<Pair<Int, RtItem>>()
        for (m in DUR_RE.findAll(text)) {
            val dur = minutes(m.groupValues[1].toDouble(), m.groupValues[2])
            val label = m.groupValues[3].trim()
            if (dur > 0) pos.add(m.range.first to RtItem(false, if (specialLabel(label)) Cfg.COMM_SPECIAL_MINUTES.toDouble() else dur, label))
        }
        for (m in LOOP_RE.findAll(text)) {
            val dur = minutes(m.groupValues[1].toDouble(), m.groupValues[2].ifEmpty { "min" })
            val foc = if (m.groupValues[3].isNotEmpty()) minutes(m.groupValues[3].toDouble(), m.groupValues[4]) else 100.0
            if (dur > 0) pos.add(m.range.first to RtItem(true, dur, "", if (foc > 0) foc else 100.0))
        }
        r.items.addAll(pos.sortedBy { it.first }.map { it.second })
        for ((key, name) in FLUCT_KEYS) {
            Regex(Regex.escape(name) + """[ \t]*[:：][ \t]*$RANGE""").find(text)?.let { m ->
                r.fluct[key] = m.groupValues[1].toDouble() to m.groupValues[2].toDouble()
            }
        }
        for (m in LIST_RE.findAll(text)) {
            val name = m.groupValues[1].trim()
            val body = m.groupValues[2]
            if (name == "设备列表") { r.devices = body.split(',', '，').map { it.trim() }.filter { it.isNotEmpty() }; continue }
            r.lists[name] = parseList(body)
            if (m.groupValues[3].isNotEmpty()) r.base.add(name)
            DEV_WIN_RE.find(name)?.let { r.windows[it.groupValues[1].toInt() - 1] = name }
        }
        DIFF_RE.find(text)?.let { m -> r.diff = m.groupValues[1].toDouble().toInt() to m.groupValues[2].toDouble().toInt() }
        for ((key, name) in listOf("skip" to "不选择的词条", "bad" to "违规词条")) {
            val items = r.lists[name] ?: Regex(Regex.escape(name) + """[ \t]*[:：][ \t]*[{｛]([^{}｛｝\n]*)[}｝]""").find(text)?.let { parseList(it.groupValues[1]) } ?: emptyList()
            val names = items.map { it.name }
            if (key == "skip") r.skipTerms = names else r.badTerms = names
        }
        return if (r.ok()) r else null
    }

    // ══════════════ 日程 ══════════════
    /** 分钟 → 整秒 (四舍五入; 同 routine._secs). */
    fun secs(minutes: Double): Long = Math.floor(minutes * 60.0 + 0.5).toLong()

    /** 专注 fMin 分钟之后休息多少整分钟 = round(F(f)), 至少 1 分钟 (同 routine._rest_min). */
    fun restMin(fMin: Double): Long = maxOf(1, Math.rint(computeF(fMin)).toInt()).toLong()

    /** 一个循环 (总长 totalS 秒, 每轮专注 nS 秒) → [("focus" | "rest", 秒)]. 同 routine.loop_pieces (1.0.400):
     *  循环总以休息结束, 休息的末尾对上循环的末尾: 满轮能排几轮排几轮; 剩下的时间 R 做最后一轮, 专注提前结束, 休息随这一轮的专注长度重新算
     *  (解 f + F(f) = R, 休息取整分钟, 专注 = R - 休息); 剩下的太短 (专注不到 1 分钟) 并进上一次休息; 一轮都排不了就只剩专注. */
    fun loopPieces(totalS: Long, nS: Long): List<Pair<String, Long>> {
        val restN = restMin(nS / 60.0) * 60
        val cyc = nS + restN
        val k = totalS / cyc
        val out = ArrayList<Pair<String, Long>>()
        for (i in 0 until k) { out.add("focus" to nS); out.add("rest" to restN) }
        val left = totalS - k * cyc
        if (left > 0) {
            var lo = 0.0
            var hi = left / 60.0
            repeat(60) {
                val mid = (lo + hi) / 2.0
                if (mid + computeF(mid) < left / 60.0) lo = mid else hi = mid
            }
            val restS = restMin(hi) * 60
            if (left - restS >= 60) { out.add("focus" to left - restS); out.add("rest" to restS) }
            else if (out.isNotEmpty()) out[out.size - 1] = "rest" to (out.last().second + left)
            else out.add("focus" to totalS)
        }
        return out
    }

    /** [start, end) 这个循环里的专注 / 休息段 (以休息结束, 末尾对上 end). extraMin: 最后那次休息的结束比 end 晚多少分钟 (休息至少留 1 分钟). */
    fun loopSegs(start: LocalDateTime, end: LocalDateTime, nMin: Double, loop: Int = -1, extraMin: Long = 0): List<RtSeg> {
        val totalS = Math.floor(java.time.Duration.between(start, end).toNanos() / 1e9 + 0.5).toLong()
        val out = ArrayList<RtSeg>()
        var t = start
        var fm = 0.0
        for ((kind, s) in loopPieces(totalS, secs(nMin))) {
            val e = t.plusSeconds(s)
            if (kind == "focus") fm = s / 60.0                      // fm = 这一轮 (专注 + 随后的休息) 计划的专注分钟, 提前结束的比 n 短
            out.add(RtSeg(kind, t, e, if (kind == "focus") "专注" else "休息", loop, false, nMin, fm))
            t = e
        }
        if (extraMin != 0L && out.isNotEmpty() && out.last().kind == "rest") {
            val l = out.last()
            out[out.size - 1] = l.copy(end = maxOf(l.start.plusMinutes(1), l.end.plusMinutes(extraMin)))
        }
        return out
    }

    fun wakeAt(r: RoutineSpec, d: LocalDate, seed: String): LocalDateTime {
        // 起床后首段就是特殊空闲时，也完整保留固定半小时。
        val (lo, hi) = if (r.items.firstOrNull()?.let { !it.isLoop && specialLabel(it.label) } == true) (0.0 to 0.0) else r.fluct.getValue("sleep_end")
        val delay = r.sleepDelayFor(d.minusDays(1))
        return d.atStartOfDay().plusSeconds(((r.startFor(d) + rint("$seed|wake|$d", lo, hi)) * 60L) + delay * 15L)
    }

    /** [a, b] 里对方起床的时刻 (按时间排) = 每天睡眠段的结束 (wakeAt). 共时闹钟 (1.0.359) 据此响铃; 同 routine.wake_times. */
    fun wakeTimes(r: RoutineSpec, a: LocalDateTime, b: LocalDateTime, seed: String): List<LocalDateTime> {
        val out = ArrayList<LocalDateTime>()
        var d = a.toLocalDate().minusDays(1)
        while (!d.isAfter(b.toLocalDate().plusDays(1))) {
            val w = wakeAt(r, d, seed)
            if (!w.isBefore(a) && !w.isAfter(b)) out.add(w)
            d = d.plusDays(1)
        }
        return out
    }

    /** d 这一天 (从起床到下一次起床) 的日程, 活动结束锚定初始起点累计时长，各段首尾相接，最后一项结束立即睡眠。 */
    fun dayPlan(r: RoutineSpec, d: LocalDate, seed: String, fluct: Boolean = true): List<RtSeg> {
        val ck = "$d|$seed|$fluct"
        r.plans[ck]?.let { return it }
        if (r.plans.size > 64) r.plans.clear()
        return computeDay(r, d, seed, fluct).also { r.plans[ck] = it }
    }

    private fun computeDay(r: RoutineSpec, d: LocalDate, seed: String, fluct: Boolean): List<RtSeg> {
        val base = wakeAt(r, d, seed)
        var segs = ArrayList<RtSeg>()
        var c = base
        var nominal = d.atStartOfDay().plusMinutes(r.startFor(d).toLong())
        for ((idx, it) in r.items.withIndex()) {
            nominal = nominal.plusNanos((it.dur * 60e9).toLong())
            var end = nominal
            if (!it.isLoop) {
                if (c.isBefore(end)) segs.add(RtSeg("idle", c, end, it.label))
            }
            else {
                val (lo, hi) = if (fluct) r.fluct.getValue("rest_end") else (0.0 to 0.0)
                // 特殊空闲完整保留，其他活动至少留一分钟，后续固定结束边界不变。
                val next = r.items.getOrNull(idx + 1)
                val room = if (next != null && !next.isLoop && !specialLabel(next.label)) maxOf(0.0, next.dur - 1).toLong() else 0L
                val extra = if (next != null && !next.isLoop && specialLabel(next.label)) 0L else minOf(rint("$seed|le|$d|$idx", lo, hi).toLong(), room)
                if (!c.isBefore(end)) { c = end; continue }
                val part = loopSegs(c, end, it.focus, idx, extra)
                segs.addAll(part.map { it.copy(loopEnd = nominal) })
                if (part.isNotEmpty()) end = part.last().end
            }
            c = end
        }
        val n = segs.size
        val ns = segs.map { it.start }.toTypedArray()
        val ne = segs.map { it.end }.toTypedArray()
        if (fluct) {
            val fs = r.fluct.getValue("focus_start")
            val fe = r.fluct.getValue("focus_end")
            var k = 0
            for ((i, s) in segs.withIndex()) {
                if (s.kind != "focus") continue
                val ds = rint("$seed|fs|$d|$k", fs.first, fs.second)
                val de = rint("$seed|fe|$d|$k", fe.first, fe.second)
                k++
                val cs = s.start.plusMinutes(ds.toLong())
                val ce = s.end.plusMinutes(de.toLong())
                if (ChronoUnit.SECONDS.between(cs, ce) < 600) continue
                if (i > 0 && segs[i - 1].kind != "idle" && cs != s.start) {
                    if (cs.isBefore(s.start)) {
                        if (cs.isAfter(ns[i - 1].plusMinutes(1))) { ne[i - 1] = cs; ns[i] = cs }
                    } else if (cs.isAfter(ne[i - 1])) {
                        ne[i - 1] = cs                              // 循环里晚开始: 前一段休息变长, 不留空档
                        ns[i] = cs
                    }
                }
                if (i + 1 < n && ce != s.end && ce.isBefore(ne[i + 1].minusMinutes(1)) && ce.isAfter(ns[i].plusMinutes(5))) {
                    ne[i] = ce; ns[i + 1] = ce
                }
            }
        }
        val out = ArrayList<RtSeg>()
        for ((i, s) in segs.withIndex()) out.add(s.copy(start = ns[i], end = ne[i]))
        val nxt = wakeAt(r, d.plusDays(1), seed)
        val sleepDelay = r.sleepDelayFor(d)
        val sleepStart = c.plusMinutes(sleepDelay.toLong())
        if (sleepDelay > 0) out.add(RtSeg("idle", c, sleepStart, "睡眠延后", gap = true))
        if (sleepStart.isBefore(nxt)) out.add(RtSeg("sleep", sleepStart, nxt, "睡眠"))
        return out.sortedBy { it.start }
    }

    /** [a, b) 里的日程段 (整段, 不截断), 按时间排. */
    fun planBetween(r: RoutineSpec, a: LocalDateTime, b: LocalDateTime, seed: String, fluct: Boolean = true): List<RtSeg> {
        val out = ArrayList<RtSeg>()
        var d = a.toLocalDate().minusDays(1)
        while (!d.isAfter(b.toLocalDate())) {
            for (s in dayPlan(r, d, seed, fluct)) if (s.end.isAfter(a) && s.start.isBefore(b)) out.add(s)
            d = d.plusDays(1)
        }
        out.sortBy { it.start }
        val uniq = ArrayList<RtSeg>()
        var last: RtSeg? = null
        for (s in out) {
            if (last != null && s.start.isBefore(last.end)) continue
            uniq.add(s); last = s
        }
        return uniq
    }

    /** 按到账时间使用完成奖励 (秒)。只延长循环内的休息，余量带到后续循环。 */
    data class RestContinuation(val at: LocalDateTime, val seconds: Long, val completed: Boolean)

    internal fun applyContractRest(segs: List<RtSeg>, awards: List<Pair<LocalDateTime, Long>>,
                                   busy: List<Pair<LocalDateTime, LocalDateTime>> = emptyList(),
                                   continuations: List<RestContinuation> = emptyList()): List<RtSeg> {
        val pending = awards.sortedBy { it.first }
        val continuing = continuations.sortedBy { it.at }
        var next = 0
        var follow = 0
        var balance = 0L
        var idleFrom: LocalDateTime? = null
        val out = ArrayList<RtSeg>()
        var index = 0
        while (index < segs.size) {
            val end = segs[index].loopEnd
            if (end == null) {
                val s = segs[index++]
                out.add(if (idleFrom != null && s.kind == "idle") s.copy(start = idleFrom) else s)
                idleFrom = null
                continue
            }
            val cycle = ArrayList<RtSeg>()
            while (index < segs.size && segs[index].loopEnd == end) cycle.add(segs[index++])
            idleFrom = null
            val first = cycle.first().start
            var skipFocus = false
            var i = 0
            while (i < cycle.size) {
                val piece = cycle[i]
                val start = piece.start
                while (next < pending.size && !pending[next].first.isAfter(start)) balance += pending[next++].second
                while (follow < continuing.size && !continuing[follow].at.isAfter(first)) balance += continuing[follow++].seconds
                val following = continuing.getOrNull(follow)
                val event: RestContinuation
                if (following != null && first < following.at && following.at <= start && start < end) {
                    event = following.copy(seconds = following.seconds + balance)
                    balance = 0
                    follow++
                } else if (!skipFocus && i > 0 && piece.kind == "focus" && start < end && cycle[i - 1].kind == "rest" &&
                           balance > 0 && busy.none { (a, b) -> !start.isBefore(a) && start.isBefore(b) }) {
                    event = RestContinuation(start, balance, true)
                    balance = 0
                } else if (following != null && start < following.at && following.at < minOf(piece.end, end)) {
                    event = following.copy(seconds = following.seconds + balance)
                    balance = 0
                    follow++
                } else {
                    skipFocus = false
                    i++
                    continue
                }
                var reward = event.seconds
                while (next < pending.size && !pending[next].first.isAfter(event.at)) reward += pending[next++].second
                val at = event.at
                val resume = minOf(end, at.plusSeconds(reward))
                val remainder = reward - ChronoUnit.SECONDS.between(at, resume)
                balance += if (event.completed) remainder * Cfg.COMM_REWARD_CARRY_PERCENT / 100 else remainder
                val extra = ChronoUnit.MINUTES.between(end, cycle.last().end)
                if (at > start) {
                    cycle[i] = piece.copy(end = at)
                    i++
                }
                if (resume > at) {
                    if (i > 0 && cycle[i - 1].kind == "rest" && cycle[i - 1].end == at) cycle[i - 1] = cycle[i - 1].copy(end = resume)
                    else {
                        cycle.add(i, piece.copy(kind = "rest", label = "休息", start = at, end = resume))
                        i++
                    }
                }
                cycle.subList(i, cycle.size).clear()
                if (resume >= end) {
                    idleFrom = end
                    break
                }
                val tail = loopSegs(resume, end, piece.n, piece.loop, extra).map { it.copy(loopEnd = end) }
                cycle.addAll(tail)
                if (tail.isNotEmpty()) skipFocus = true
            }
            out.addAll(cycle)
        }
        return out
    }

    fun rewardPlan(r: RoutineSpec, a: LocalDateTime, b: LocalDateTime, seed: String, now: LocalDateTime,
                   joint: Collection<JSONObject>, busy: List<Pair<LocalDateTime, LocalDateTime>>,
                   extraAwards: List<Pair<LocalDateTime, Long>> = emptyList()): List<RtSeg> {
        if (a >= b) return emptyList()
        var first = a.toLocalDate().minusDays(KEEP_DAYS.toLong())
        val awards = ArrayList<Pair<LocalDateTime, Long>>()
        val continuations = ArrayList<RestContinuation>()
        val windows = busy.toMutableList()
        for (rec in joint) {
            if (!rec.has("scheduled_reward")) continue
            val begin = runCatching { LocalDateTime.parse(rec.getString("began")) }.getOrNull() ?: continue
            val end = runCatching { LocalDateTime.parse(rec.getString("end")) }.getOrNull() ?: continue
            if (end.isAfter(now)) continue
            val resume = runCatching { LocalDateTime.parse(rec.optString("rest_until").ifEmpty { rec.getString("end") }) }.getOrNull() ?: continue
            continuations.add(RestContinuation(resume, maxOf(0L, rec.optLong("scheduled_reward")), rec.optString("result") == "completed"))
            windows.add(begin to resume)
            first = minOf(first, begin.toLocalDate())
        }
        for ((evAt, evSec) in extraAwards) {
            if (!evAt.isAfter(now) && evSec > 0L) {
                awards.add(evAt to evSec)
                first = minOf(first, evAt.toLocalDate())
            }
        }
        var d = first.minusDays(1)
        while (d <= minOf(b, now).toLocalDate()) {
            val key = d to seed
            if (!r.contractRest.containsKey(key)) {
                if (r.contractRest.size > 64) r.contractRest.clear()
                r.contractRest[key] = java.util.Optional.ofNullable(
                    contractForDay(r, d, seed)?.let { LocalDateTime.parse(it.getString("end")) to it.getLong("reward") }
                )
            }
            r.contractRest[key]?.orElse(null)?.takeIf { !it.first.isAfter(now) }?.let { awards.add(it) }
            d = d.plusDays(1)
        }
        val key = listOf(first, b.toLocalDate(), seed, awards, continuations, windows)
        val plan = r.restPlans.getOrPut(key) {
            if (r.restPlans.size >= 4) r.restPlans.clear()
            val segs = planBetween(r, first.atStartOfDay(), b.toLocalDate().plusDays(2).atStartOfDay(), seed)
            applyContractRest(segs, awards, windows, continuations)
        }
        return plan.filter { it.end.isAfter(a) && it.start.isBefore(b) }
    }

    /** 联合行动之后休息结束的时刻 t 落在某个循环里: 从 t 起"立即开始专注", 到那个循环结束; 落在循环外不影响. */
    fun shiftForJoint(segs: List<RtSeg>, t: LocalDateTime, now: LocalDateTime): List<RtSeg> {
        if (now.isBefore(t)) return segs
        for (s in segs) {
            if (s.loop < 0 || s.start.isAfter(t) || !t.isBefore(s.end)) continue
            val same = segs.filter { it.loop == s.loop && Math.abs(ChronoUnit.SECONDS.between(it.start, s.start)) < 12 * 3600 }
            val end = same.maxOf { it.end }
            if (!now.isBefore(end)) return segs
            val n = if (s.n > 0) s.n else 100.0
            val fresh = loopSegs(t, end, n, s.loop)
            val keep = ArrayList<RtSeg>()
            for (x in segs) {
                if (x in same) {
                    if (!x.end.isAfter(t)) keep.add(x) else if (x.start.isBefore(t)) keep.add(x.copy(end = t))
                } else keep.add(x)
            }
            return (keep + fresh).sortedBy { it.start }
        }
        return segs
    }

    /** 按标签主体识别特殊空闲，不把括号里的活动说明当成段类型。 */
    fun specialLabel(label: String): Boolean = "特殊空闲" in label.split('(', '（')[0]

    /** 日程段 → 主动发起谈话概率的种类: rest / special (名字里有"特殊空闲") / key (重要活动: 吃饭这类有名字的) / idle (普通空闲, 睡眠延迟留下的空档) / focus / sleep. */
    fun segClass(s: RtSeg): String {
        if (s.kind != "idle") return s.kind
        if (s.gap) return "idle"
        val head = s.label.split('(', '（')[0].trim()
        if ("特殊空闲" in head) return "special"
        return if (plain(s.label)) "idle" else "key"
    }

    fun statusIn(segs: List<RtSeg>, now: LocalDateTime): RtSeg? = segs.firstOrNull { !it.start.isAfter(now) && now.isBefore(it.end) }

    // ══════════════ 带波动的概率 ══════════════
    fun fluctList(items: List<RtListItem>, seed: String, base: Boolean, xValue: Double? = null): List<Pair<String, Double>> {
        val res = resolveList(items, xValue)
        if (!base) return res
        val total = res.sumOf { it.second }
        var out = res.map { (n, p) -> n to p * (1.0 + (u01("$seed|$n") * 2.0 - 1.0) * BASE_FLUCT) }
        val s2 = out.sumOf { it.second }
        if (total >= 99.99 && s2 > 0) out = out.map { (n, p) -> n to p * total / s2 }
        return out
    }

    fun pick(weights: List<Pair<String, Double>>, key: String): String {
        if (weights.isEmpty()) return ""
        val tot = weights.sumOf { it.second }
        if (tot <= 0) return weights[0].first
        var x = u01(key) * tot
        for ((n, p) in weights) { x -= p; if (x < 0) return n }
        return weights.last().first
    }

    /** 用户在这个区间 (整点记录的一格) 发了 n 条消息 → "聊天"的概率 (%): 0 条 0, 每小时 >= 20 条 50%, 中间均匀分配; 半小时的格子按比例. */
    fun chatPct(nMsgs: Int, minutes: Double): Double {
        val full = maxOf(1.0, CHAT_FULL_MSGS * minutes / 60.0)
        return CHAT_FULL * minOf(1.0, maxOf(0.0, nMsgs / full))
    }

    fun plain(label: String): Boolean {
        val head = label.split('(', '（')[0].trim().lowercase()
        return head in setOf("空闲", "idle", "free", "休息", "rest", "")
    }

    // ══════════════ 合约记录 ══════════════
    fun bannedIds(r: RoutineSpec): Set<String> {
        val names = (r.skipTerms + r.badTerms).map { it.replace(Regex("""\s+"""), "") }.toSet()
        val series = HashSet<String>()
        for (t in Contract.TERMS) {
            val short = t.name.substringAfter(':')
            val base = short.replace(Regex("""-(?:I{1,3}|IV|V)$"""), "")
            if (short in names || base in names || t.name in names) series.add(t.group)
        }
        return Contract.TERMS.filter { it.group in series }.map { it.id }.toSet()
    }

    private fun iso(t: LocalDateTime) = t.withNano(0).toString().let { if (it.length == 16) "$it:00" else it }

    fun contractForDay(r: RoutineSpec, d: LocalDate, seed: String): JSONObject? {
        if (u01("$seed|ct|$d") >= CONTRACT_DAY_P) return null
        val banned = bannedIds(r)
        val pool = Contract.TERMS.map { it.id }.filter { it !in banned }
        val (lo, hi) = r.diff
        val target = rint("$seed|ct|$d|lv", lo.toDouble(), hi.toDouble())     // 这个合约要凑到的危机等级 (落在 [lo, hi] 里)
        var best: List<String>? = null
        for (attempt in 0 until 40) {
            val order = pool.sortedBy { u01("$seed|ct|$d|$attempt|$it") }
            var terms = ArrayList<String>()
            for (t in order) {
                if (Contract.blockedBy(t, terms) != null) continue
                val trial = terms + t
                if (Contract.needsOf(t, trial) != null || Contract.levelOf(trial) > hi) continue
                terms = ArrayList(trial)
                if (Contract.levelOf(terms) >= target) break
            }
            val cleaned = Contract.clean(terms, true)
            val lv = Contract.levelOf(cleaned)
            if (best == null) best = cleaned
            if (lv in lo..hi) { best = cleaned; break }
        }
        val terms = best ?: emptyList()
        val lv = Contract.levelOf(terms)
        val mins = 10 * 60 + rint("$seed|ct|$d|t", 0.0, 11.0 * 60)
        val end = d.atStartOfDay().plusMinutes(mins.toLong())
        return JSONObject().put("result", "completed").put("end", iso(end)).put("level", lv).put("orig_level", lv)
            .put("orig", JSONArray(terms)).put("terms", JSONArray(terms)).put("rand", JSONArray()).put("reward", Contract.restReward(lv, terms))
    }

    /** 最近 days 天里已经结束的合约记录 (从新到旧). */
    fun contractsBefore(r: RoutineSpec, now: LocalDateTime, seed: String, days: Int = 14): List<JSONObject> {
        val out = ArrayList<JSONObject>()
        for (i in 0 until days) {
            val rec = contractForDay(r, now.toLocalDate().minusDays(i.toLong()), seed) ?: continue
            if (!LocalDateTime.parse(rec.getString("end")).isAfter(now)) out.add(rec)
        }
        out.sortByDescending { it.getString("end") }
        return out
    }
}

/** 对方实际发生过的数据: 时间线 (一段段 [kind, 开始, 结束, 名字]) 和整点记录的格子. 存成 JSON 文件. */
class RoutineStore(val file: File, var r: RoutineSpec, val seed: String) {
    var upto: LocalDateTime? = null
    val tl = ArrayList<Array<String>>()
    val cells = LinkedHashMap<String, Pair<Int, String>>()
    /** 和用户真的一起完成过的联合行动的合约记录 (按完成先后), 同合约记录的格式 + "id". */
    var joint: List<JSONObject> = emptyList()
    var dirty = false

    init { load() }

    private fun load() {
        val d = Store.readObj(file) ?: return
        if (d.optString("seed") != seed) return
        runCatching {
            upto = d.optString("upto").takeIf { it.isNotEmpty() }?.let { LocalDateTime.parse(it) }
            val a = d.optJSONArray("tl") ?: JSONArray()
            for (i in 0 until a.length()) a.optJSONArray(i)?.takeIf { it.length() == 4 }?.let { tl.add(arrayOf(it.getString(0), it.getString(1), it.getString(2), it.getString(3))) }
            val c = d.optJSONObject("cells") ?: JSONObject()
            for (k in c.keys()) c.optJSONArray(k)?.takeIf { it.length() == 2 }?.let { cells[k] = it.getInt(0) to it.getString(1) }
            val ja = d.optJSONArray("joint") ?: JSONArray()
            joint = (0 until ja.length()).mapNotNull { ja.optJSONObject(it) }.filter { it.optString("id").isNotEmpty() && it.optString("end").isNotEmpty() }
        }.onFailure { upto = null; tl.clear(); cells.clear() }
    }

    @Synchronized
    fun payload(): JSONObject {
        val c = JSONObject()
        for ((k, v) in cells) c.put(k, JSONArray().put(v.first).put(v.second))
        return JSONObject().put("seed", seed).put("upto", upto?.let { iso(it) } ?: "")
            .put("tl", JSONArray(tl.map { JSONArray(it.toList()) })).put("cells", c)
            .put("joint", JSONArray(joint.map { JSONObject(it.toString()) }))
    }

    private fun iso(t: LocalDateTime): String = t.withNano(0).toString().let { if (it.length == 16) "$it:00" else it }

    /** 记一条真实完成的联合行动合约 (id 去重). 返回是不是新记的. */
    @Synchronized
    fun addJoint(rec: JSONObject): Boolean {
        val id = rec.optString("id")
        if (id.isEmpty()) return false
        val existing = joint.firstOrNull { it.optString("id") == id }
        if (existing != null) {
            if (existing.toString() == rec.toString()) return false
            for (key in rec.keys()) existing.put(key, rec.get(key))
            dirty = true
            return true
        }
        joint = (joint + rec).sortedBy { it.getString("end") }.takeLast(Routine.KEEP_JOINT)
        dirty = true
        return true
    }

    /** 合约记录 (最近完成的 n 个, 从新到旧): 真的一起完成过的联合行动排在前面, 不够的用按日程生成的补. */
    @Synchronized
    fun recentContracts(now: LocalDateTime, n: Int = 5): List<JSONObject> {
        val real = joint.filter {
            val end = runCatching { LocalDateTime.parse(it.getString("end")) }.getOrNull() ?: return@filter false
            it.optString("result") == "completed" && !end.isAfter(now)
        }.sortedByDescending { it.getString("end") }
        return (real + Routine.contractsBefore(r, now, seed)).take(n)
    }

    private fun append(kind: String, a: LocalDateTime, b: LocalDateTime, label: String) {
        if (!b.isAfter(a)) return
        val last = tl.lastOrNull()
        if (last != null && last[0] == kind && last[3] == label && last[2] == iso(a)) last[2] = iso(b) else tl.add(arrayOf(kind, iso(a), iso(b), label))
    }

    /** 把时间线补到 now (整分钟). segsFn(a, b): 现在生效的日程; override: (kind, label) = 这段时间对方在联合行动里. */
    /** override: (kind, label, since) = 对方在联合行动里, 从 since (null = 整段) 起的时间按这个记, since 之前的按日程补. */
    @Synchronized
    fun fillTimeline(now0: LocalDateTime, segsFn: (LocalDateTime, LocalDateTime) -> List<RtSeg>, override: Triple<String, String, LocalDateTime?>? = null) {
        val now = now0.withSecond(0).withNano(0)
        if (upto == null) upto = now.toLocalDate().minusDays(Routine.BACKFILL_DAYS.toLong()).atStartOfDay()
        val floor = now.toLocalDate().minusDays(Routine.SYNC_MAX_DAYS.toLong()).atStartOfDay()
        if (upto!!.isBefore(floor)) upto = floor
        val a = upto!!
        if (!now.isAfter(a)) return
        val since = override?.third?.withSecond(0)?.withNano(0)
        if (override != null && (since == null || !since.isAfter(a))) append(override.first, a, now, override.second)
        else {
            val stop = if (override == null) now else minOf(now, since!!)       // 联合行动开始之前没记到的部分 (好几分钟没调用) 按日程补, 不算联合行动
            var cur = a
            for (s in segsFn(a, stop)) {
                val s0 = maxOf(cur, s.start)
                val s1 = minOf(stop, s.end)
                if (s0.isAfter(cur)) append("idle", cur, s0, "空闲")
                if (s1.isAfter(s0)) { append(s.kind, s0, s1, s.label); cur = s1 }
            }
            if (cur.isBefore(stop)) append("idle", cur, stop, "空闲")
            if (override != null && stop.isBefore(now)) append(override.first, stop, now, override.second)
        }
        upto = now
        dirty = true
        val cut = iso(now.toLocalDate().minusDays(Routine.KEEP_DAYS.toLong()).atStartOfDay())
        tl.removeAll { it[2] <= cut }
        cells.keys.removeAll { it < cut }
    }

    /** [a, b) 里已经发生的时间线段 (截断到 [a, min(b, upto)]). */
    @Synchronized
    fun segments(a: LocalDateTime, b0: LocalDateTime): List<RtSeg> {
        val up = upto ?: return emptyList()
        val b = minOf(b0, up)
        val out = ArrayList<RtSeg>()
        for (x in tl) {
            val xs = runCatching { LocalDateTime.parse(x[1]) }.getOrNull() ?: continue
            val xe = runCatching { LocalDateTime.parse(x[2]) }.getOrNull() ?: continue
            val s = maxOf(a, xs)
            val e = minOf(b, xe)
            if (e.isAfter(s)) out.add(RtSeg(x[0], s, e, x[3]))
        }
        return out
    }

    @Synchronized
    fun minutes(a: LocalDateTime, b: LocalDateTime, kinds: Set<String>? = null): Double =
        segments(a, b).filter { kinds == null || it.kind in kinds }.sumOf { ChronoUnit.SECONDS.between(it.start, it.end) / 60.0 }

    /** 把还没记的整点记录格子补上. fineFn(整点) 为真的小时分成两个半小时. msgsFn(a, b): 这个区间里用户发了几条消息. */
    @Synchronized
    fun fillCells(now: LocalDateTime, msgsFn: (LocalDateTime, LocalDateTime) -> Int, fineFn: (LocalDateTime) -> Boolean = { false }) {
        val up = upto ?: return
        val first = tl.firstOrNull()?.let { runCatching { LocalDateTime.parse(it[1]) }.getOrNull() } ?: return
        val limit = minOf(now, up)
        var d = maxOf(first.toLocalDate(), limit.toLocalDate().minusDays(Routine.SYNC_MAX_DAYS.toLong()))
        while (!d.isAfter(limit.toLocalDate())) {
            val day0 = d.atStartOfDay()
            for (h in 0 until 24) {
                val t = day0.plusHours(h.toLong())
                val parts = if (fineFn(t)) listOf(t to 30, t.plusMinutes(30) to 30) else listOf(t to 60)
                for ((st, ln) in parts) {
                    if (st.isBefore(first) || st.plusMinutes(ln.toLong()).isAfter(limit)) continue
                    val key = cellKey(st)
                    if (cells[key]?.second?.isNotEmpty() == true) continue   // 空文本 = 旧版本留下的睡着的格子 (1.0.368 之前不写"睡眠"): 重新算一次
                    cells[key] = ln to cellText(st, ln, msgsFn(st, st.plusMinutes(ln.toLong())))
                    dirty = true
                }
            }
            d = d.plusDays(1)
        }
    }

    private fun cellKey(st: LocalDateTime) = "%04d-%02d-%02dT%02d:%02d".format(st.year, st.monthValue, st.dayOfMonth, st.hour, st.minute)

    /** 这一格对方做了什么 ("" = 时间线里没有这段时间). 睡眠占一半以上 → "睡眠" (同 OIT 的整点记录). */
    fun cellText(st: LocalDateTime, ln: Int, nMsgs: Int): String {
        val en = st.plusMinutes(ln.toLong())
        val by = LinkedHashMap<Pair<String, String>, Double>()
        for (s in segments(st, en)) {
            val k = s.kind to s.label
            by[k] = (by[k] ?: 0.0) + ChronoUnit.SECONDS.between(s.start, s.end) / 60.0
        }
        val sleep = by.filter { it.key.first == "sleep" }.values.sum()
        if (by.isEmpty()) return ""
        if (sleep >= ln / 2.0) return Routine.SLEEP_CELL                // OIT 的规则 (MECHANICS 8.2): 睡眠占了这一格一半以上记成"睡眠"
        val awake = by.filter { it.key.first != "sleep" }.values.sum()
        val focus = by.filter { it.key.first == "focus" }.values.sum()
        val key = "$seed|cell|${cellKey(st)}"
        if (focus >= awake / 2.0 && focus > 0) {
            return Routine.pick(Routine.resolveList(r.lists["整点记录专注填写列表"] ?: emptyList()), key).ifEmpty { r.focusLabel.ifEmpty { "专注" } }
        }
        val named = LinkedHashMap<String, Double>()
        for ((k, v) in by) if (k.first == "idle" && !Routine.plain(k.second)) named[k.second] = (named[k.second] ?: 0.0) + v
        if (named.isNotEmpty()) {
            val (label, v) = named.entries.maxByOrNull { it.value }!!.let { it.key to it.value }
            if (v >= (awake - focus) / 2.0) return label
        }
        val items = r.lists["整点记录休息填写列表"] ?: emptyList()
        return Routine.pick(Routine.resolveList(items, Routine.chatPct(nMsgs, ln.toDouble())), key).ifEmpty { "休息" }
    }

    /** 今天已经结束的格子: ["09:00 英语", ...]. */
    @Synchronized
    fun logLines(now: LocalDateTime): List<String> {
        val day = "%04d-%02d-%02d".format(now.year, now.monthValue, now.dayOfMonth)
        val out = ArrayList<String>()
        for (key in cells.keys.sorted()) {
            val (ln, text) = cells[key] ?: continue
            if (!key.startsWith(day) || text.isEmpty()) continue
            val st = runCatching { LocalDateTime.parse(key + ":00") }.getOrNull() ?: continue
            if (st.plusMinutes(ln.toLong()).isAfter(now)) continue
            out.add("%02d:%02d %s".format(st.hour, st.minute, text))
        }
        return out
    }

    @Synchronized
    fun dayMinutes(d: LocalDate, kinds: Set<String>): Double = minutes(d.atStartOfDay(), d.plusDays(1).atStartOfDay(), kinds)
    fun awakeFreeMinutes(d: LocalDate) = dayMinutes(d, setOf("rest", "idle"))
    fun monthDays(now: LocalDateTime): List<LocalDate> = (1..now.dayOfMonth).map { LocalDate.of(now.year, now.monthValue, it) }

    /** d 这天每个联网理由的分钟数 (只算已经过去的部分). */
    fun netByReason(d: LocalDate): Map<String, Double> {
        val total = awakeFreeMinutes(d) * Routine.NET_SHARE
        val items = r.lists["联网时间理由列表"] ?: emptyList()
        if (items.isEmpty() || total <= 0) return emptyMap()
        val w = Routine.fluctList(items, "$seed|net|$d", "联网时间理由列表" in r.base)
        val out = LinkedHashMap<String, Double>()
        for ((n, p) in w) if (p > 0) out[n] = total * p / 100.0
        return out
    }

    /** d 这天第 dev 台设备每个程序的秒数 (第一台用在专注的时间, 其余用在休息 / 空闲的时间; 没写满 100% 的剩下算"空白"). */
    fun windowSeconds(d: LocalDate, dev: Int): Map<String, Double> {
        val name = r.windows[dev] ?: return emptyMap()
        val items = r.lists[name] ?: return emptyMap()
        if (items.isEmpty()) return emptyMap()
        val used = if (dev == 0) dayMinutes(d, setOf("focus")) else awakeFreeMinutes(d)
        val w = Routine.fluctList(items, "$seed|win$dev|$d", name in r.base)
        val out = LinkedHashMap<String, Double>()
        for ((n, p) in w) if (p > 0) { val k = if (n == "空白") "" else n; out[k] = (out[k] ?: 0.0) + used * 60.0 * p / 100.0 }   // 名单里明写的"空白"和没写满的剩余是同一项
        val rest = maxOf(0.0, 100.0 - w.sumOf { it.second })
        if (rest > 0.05) out[""] = (out[""] ?: 0.0) + used * 60.0 * rest / 100.0
        return out
    }
}
