package com.obliphur.oit.ai

import com.obliphur.oit.OitApp
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.ArrayDeque
import java.util.Locale

/** 每次只重试当前请求，诊断与用量日志不保留正文、图片、密钥或服务地址。 */
internal object RequestPolicy {
    private const val USAGE_MAX_BYTES = 2L * 1024L * 1024L
    private const val USAGE_KEEP_LINES = 2000
    private val usageLock = Any()
    private val records = ArrayDeque<String>()
    private val routes = LinkedHashMap<List<String>, Pair<Long, String>>()
    private val fields = Regex("reasoning|effort|thinking|budget_tokens|output_config", RegexOption.IGNORE_CASE)
    private val rejected = Regex("unsupported|not support|unknown|invalid|unexpected|not (allowed|permitted|available)|unrecognized|must be|only supports|extra inputs|不支持|未知|无效|不允许", RegexOption.IGNORE_CASE)
    private val excluded = Regex("quota|balance|billing|credit|rate limit|余额|额度|context length", RegexOption.IGNORE_CASE)

    fun transportError(message: String) = !fields.containsMatchIn(message) &&
        Regex("stream|cache|max_tokens|max_completion_tokens|maxOutputTokens|max_output_tokens", RegexOption.IGNORE_CASE).containsMatchIn(message)

    @Synchronized fun recent(clear: Boolean = false): String {
        if (clear) { records.clear(); routes.clear() }
        return records.joinToString("\n\n").ifEmpty { "暂无请求" }
    }

    @Synchronized private fun append(text: String) {
        records.addFirst(text)
        if (records.size > 60) records.removeLast()
    }

    private fun usageFile(): File? = runCatching {
        if (!OitApp.isInitialized()) return null
        File(OitApp.instance.core.dir, "ai_usage.jsonl")
    }.getOrNull()

    private fun parseUsage(usage: JSONObject?): LongArray {
        // [input, cached, cacheWrite, output, reasoning]
        if (usage == null) return LongArray(5)
        if (usage.has("promptTokenCount") || usage.has("candidatesTokenCount") || usage.has("thoughtsTokenCount")) {
            return longArrayOf(
                usage.optLong("promptTokenCount").coerceAtLeast(0L),
                usage.optLong("cachedContentTokenCount").coerceAtLeast(0L),
                0L,
                usage.optLong("candidatesTokenCount").coerceAtLeast(0L) +
                    usage.optLong("thoughtsTokenCount").coerceAtLeast(0L),
                usage.optLong("thoughtsTokenCount").coerceAtLeast(0L),
            )
        }
        if (usage.has("input_tokens") && usage.optJSONObject("input_tokens_details") != null) {
            val cached = usage.optJSONObject("input_tokens_details")?.optLong("cached_tokens")?.coerceAtLeast(0L) ?: 0L
            val reasoning = usage.optJSONObject("output_tokens_details")?.optLong("reasoning_tokens")?.coerceAtLeast(0L) ?: 0L
            return longArrayOf(
                usage.optLong("input_tokens").coerceAtLeast(0L),
                cached,
                0L,
                usage.optLong("output_tokens").coerceAtLeast(0L),
                reasoning,
            )
        }
        if (usage.has("input_tokens")) {
            val read = usage.optLong("cache_read_input_tokens").coerceAtLeast(0L)
            val write = usage.optLong("cache_creation_input_tokens").coerceAtLeast(0L)
            val reasoning = usage.optJSONObject("output_tokens_details")?.optLong("reasoning_tokens")?.coerceAtLeast(0L) ?: 0L
            return longArrayOf(
                usage.optLong("input_tokens").coerceAtLeast(0L) + read + write,
                read,
                write,
                usage.optLong("output_tokens").coerceAtLeast(0L),
                reasoning,
            )
        }
        val cached = usage.optLong("prompt_cache_hit_tokens").takeIf { it > 0L }
            ?: (usage.optJSONObject("prompt_tokens_details")?.optLong("cached_tokens")?.coerceAtLeast(0L) ?: 0L)
        val det = usage.optJSONObject("completion_tokens_details") ?: usage.optJSONObject("output_tokens_details")
        val reasoning = det?.optLong("reasoning_tokens")?.coerceAtLeast(0L) ?: 0L
        return longArrayOf(
            usage.optLong("prompt_tokens").coerceAtLeast(0L),
            cached.coerceAtLeast(0L),
            0L,
            usage.optLong("completion_tokens").coerceAtLeast(0L),
            reasoning,
        )
    }

    private val courseExact = setOf("课程", "课程教学", "摘要", "学习工坊", "素养框架", "学习报告", "学习报告评语", "英语素养")
    private val coursePrefixes = listOf("课程", "刷题", "素养", "Stage 0", "文言", "学习工坊", "英语", "文学", "题库", "阅卷", "微课", "出题", "批改")
    private val commExact = setOf("日常沟通", "后台沟通", "情景小屋", "长期记忆", "记忆整理", "后台分析", "图片识别", "联网搜索", "音乐复盘")
    private val commKeywords = listOf("沟通", "小屋", "记忆", "分析", "识别", "搜索", "关系", "人设", "共读", "服装")
    private val bgExact = setOf("摘要", "长期记忆", "记忆整理", "后台沟通", "后台分析", "音乐复盘", "过程评估", "压缩", "记忆压缩", "学习报告评语")
    private val bgPrefixes = listOf("后台", "自动", "压缩", "记忆压缩")
    private const val PLUS_NOTE = "注：Token 统计仅作额度消耗参考，不等同于官方 Plus 剩余额度。"

    private fun settingsFile(logFile: File? = usageFile()): File? =
        logFile?.parentFile?.let { File(it, "ai_usage_settings.json") }

    internal fun loadUsageSettings(file: File? = usageFile()): JSONObject {
        val sf = settingsFile(file)
        val raw = if (sf != null && sf.isFile) runCatching { JSONObject(sf.readText(Charsets.UTF_8)) }.getOrNull() else null
        val mode = raw?.optString("cycle_mode", "days")?.takeIf { it == "days" || it == "monthly" } ?: "days"
        return JSONObject()
            .put("cycle_mode", mode)
            .put("cycle_days", (raw?.optInt("cycle_days", 7) ?: 7).coerceIn(1, 90))
            .put("reset_day", (raw?.optInt("reset_day", 1) ?: 1).coerceIn(1, 28))
            .put("reset_hour", (raw?.optInt("reset_hour", 0) ?: 0).coerceIn(0, 23))
            .put("daily_token_budget", (raw?.optLong("daily_token_budget", 0L) ?: 0L).coerceIn(0L, 500_000_000L))
            .put("large_context_threshold", (raw?.optLong("large_context_threshold", 50_000L) ?: 50_000L).coerceIn(0L, 5_000_000L))
    }

    internal fun saveUsageSettings(updates: JSONObject, file: File? = usageFile()): JSONObject {
        val cur = loadUsageSettings(file)
        updates.keys().forEach { k -> cur.put(k, updates.get(k)) }
        val mode = cur.optString("cycle_mode", "days").takeIf { it == "days" || it == "monthly" } ?: "days"
        val clean = JSONObject()
            .put("cycle_mode", mode)
            .put("cycle_days", cur.optInt("cycle_days", 7).coerceIn(1, 90))
            .put("reset_day", cur.optInt("reset_day", 1).coerceIn(1, 28))
            .put("reset_hour", cur.optInt("reset_hour", 0).coerceIn(0, 23))
            .put("daily_token_budget", cur.optLong("daily_token_budget", 0L).coerceIn(0L, 500_000_000L))
            .put("large_context_threshold", cur.optLong("large_context_threshold", 50_000L).coerceIn(0L, 5_000_000L))
        val sf = settingsFile(file)
        if (sf != null) runCatching {
            synchronized(usageLock) {
                sf.parentFile?.mkdirs()
                val tmp = File(sf.parentFile, sf.name + ".tmp")
                tmp.writeText(clean.toString(2), Charsets.UTF_8)
                if (!tmp.renameTo(sf)) {
                    sf.writeText(clean.toString(2), Charsets.UTF_8)
                    tmp.delete()
                }
            }
        }
        return clean
    }

    private fun currentCycleStart(cfg: JSONObject, now: LocalDateTime = LocalDateTime.now()): LocalDateTime {
        val hour = cfg.optInt("reset_hour", 0).coerceIn(0, 23)
        return if (cfg.optString("cycle_mode") == "monthly") {
            val day = cfg.optInt("reset_day", 1).coerceIn(1, 28)
            var anchor = now.withDayOfMonth(day).withHour(hour).withMinute(0).withSecond(0).withNano(0)
            if (now.isBefore(anchor)) {
                val prev = now.minusMonths(1)
                anchor = prev.withDayOfMonth(minOf(day, prev.toLocalDate().lengthOfMonth()))
                    .withHour(hour).withMinute(0).withSecond(0).withNano(0)
            }
            anchor
        } else {
            val cycleDays = cfg.optInt("cycle_days", 7).coerceIn(1, 90)
            var anchor = now.withHour(hour).withMinute(0).withSecond(0).withNano(0)
            if (now.isBefore(anchor)) anchor = anchor.minusDays(1)
            anchor.minusDays((cycleDays - 1).toLong())
        }
    }

    private fun isBgTask(task: String): Boolean {
        val t = task.trim()
        return t in bgExact || bgPrefixes.any { t.startsWith(it) }
    }

    private fun isRetryOrFail(r: JSONObject): Boolean {
        val out = r.optString("outcome")
        if (r.optBoolean("is_retry") || out.startsWith("降级")) return true
        return out.isNotEmpty() && out != "成功"
    }

    private fun categoryOf(task: String, isCourse: Boolean = false): String {
        val t = task.trim()
        if (isCourse || t in courseExact || coursePrefixes.any { t.startsWith(it) } || t.endsWith("检验")) return "course"
        if (t in commExact || commKeywords.any { it in t }) return "comm"
        return "other"
    }

    internal fun recordUsage(
        task: String,
        model: String,
        protocol: String,
        effort: String,
        outcome: String,
        elapsedMs: Long,
        usage: JSONObject?,
        images: Int,
        isCourse: Boolean = false,
        contextReason: String = "",
        isBg: Boolean? = null,
        isRetry: Boolean? = null,
        file: File? = usageFile(),
    ) {
        if (file == null) return
        val u = parseUsage(usage)
        val now = LocalDateTime.now().withNano(0)
        val cleanTask = task.ifEmpty { "模型调用" }.take(40)
        val row = JSONObject()
            .put("ts", now.format(DateTimeFormatter.ISO_LOCAL_DATE_TIME))
            .put("day", now.toLocalDate().toString())
            .put("category", categoryOf(cleanTask, isCourse))
            .put("task", cleanTask)
            .put("model", model.substringBefore('?').ifEmpty { "默认" }.take(80))
            .put("usage_version", 3)
            .put("event_type", "call")
            .put("protocol", protocol.take(20))
            .put("effort", effort.ifEmpty { "默认" }.take(24))
            .put("images", images.coerceAtLeast(0))
            .put("elapsed_ms", elapsedMs.coerceAtLeast(0L))
            .put("outcome", outcome.take(60))
            .put("is_bg", isBg ?: isBgTask(cleanTask))
            .put("is_retry", isRetry ?: outcome.startsWith("降级"))
            .put("input_tokens", u[0])
            .put("cached_tokens", u[1])
            .put("cache_write_tokens", u[2])
            .put("output_tokens", u[3])
            .put("reasoning_tokens", u[4])
        if (contextReason.isNotEmpty()) row.put("context_reason", contextReason.take(40))
        appendUsageRow(row, file)
    }

    private fun appendUsageRow(row: JSONObject, file: File?) {
        if (file == null) return
        runCatching {
            synchronized(usageLock) {
                file.parentFile?.mkdirs()
                file.appendText(row.toString() + "\n", Charsets.UTF_8)
                if (file.length() > USAGE_MAX_BYTES) {
                    val kept = file.readLines(Charsets.UTF_8).takeLast(USAGE_KEEP_LINES)
                    val tmp = File(file.parentFile, file.name + ".tmp")
                    tmp.writeText(kept.joinToString("\n") + "\n", Charsets.UTF_8)
                    if (!tmp.renameTo(file)) {
                        file.writeText(kept.joinToString("\n") + "\n", Charsets.UTF_8)
                        tmp.delete()
                    }
                }
            }
        }
    }

    internal fun clearUsage(file: File? = usageFile()): Boolean = synchronized(usageLock) {
        if (file == null) false else runCatching { if (file.exists()) file.delete() else true }.getOrDefault(false)
    }

    private fun pct(num: Long, den: Long): String =
        if (den > 0L) String.format(Locale.US, "%.1f%%", num * 100.0 / den) else "0.0%"

    internal fun usageReport(
        days: Int = 7,
        recentLimit: Int = 40,
        category: String = "all",
        cycle: Boolean = false,
        file: File? = usageFile(),
    ): String {
        val catFilter = if (category in listOf("all", "comm", "course")) category else "all"
        val catLabel = when (catFilter) { "comm" -> "沟通"; "course" -> "课程"; else -> "总" }
        val pathText = file?.absolutePath ?: "未初始化"
        val cfg = loadUsageSettings(file)
        val sinceDt = if (cycle) currentCycleStart(cfg) else null
        val windowLabel = if (sinceDt != null) {
            "当前重置周期（自 ${sinceDt.format(DateTimeFormatter.ofPattern("MM-dd HH:mm"))} 起）"
        } else if (days > 0) "近 $days 天" else "全部记录"
        if (file == null || !file.isFile) {
            return "视图：$catLabel  |  范围：$windowLabel  |  日志文件：$pathText\n$PLUS_NOTE\n暂无用量记录。"
        }
        val cutoff = if (sinceDt == null && days > 0) LocalDate.now().minusDays((days - 1).toLong()).toString() else ""
        val today = LocalDate.now().toString()
        val allCalls = ArrayList<JSONObject>()
        val qSeen = HashSet<String>()
        var qCount = 0
        var studySec = 0L
        synchronized(usageLock) {
            runCatching {
                file.forEachLine(Charsets.UTF_8) { line ->
                    val trimmed = line.trim()
                    if (trimmed.isEmpty()) return@forEachLine
                    val obj = runCatching { JSONObject(trimmed) }.getOrNull() ?: return@forEachLine
                    val inWindow = if (sinceDt != null) {
                        val tsRaw = obj.optString("ts").take(19)
                        val dt = if (tsRaw.isNotEmpty()) runCatching { LocalDateTime.parse(tsRaw) }.getOrNull() else null
                        if (dt != null) !dt.isBefore(sinceDt) else obj.optString("day") >= sinceDt.toLocalDate().toString()
                    } else {
                        cutoff.isEmpty() || obj.optString("day") >= cutoff
                    }
                    if (!inWindow) return@forEachLine
                    when (obj.optString("event_type", "call")) {
                        "question_done" -> {
                            val qh = obj.optString("qid_hash")
                            if (qh.isNotEmpty()) {
                                if (qSeen.add("${obj.optString("day")}:$qh")) qCount++
                            } else qCount++
                        }
                        "study_time" -> studySec += obj.optLong("seconds").coerceAtLeast(0L)
                        else -> {
                            if (!obj.has("usage_version") && obj.optString("protocol") == "gemini") {
                                obj.put("output_tokens", obj.optLong("output_tokens") + obj.optLong("reasoning_tokens"))
                            }
                            allCalls.add(obj)
                        }
                    }
                }
            }
        }
        class Bucket(var calls: Int = 0, var ok: Int = 0, var input: Long = 0L, var cached: Long = 0L,
                     var cacheWrite: Long = 0L, var output: Long = 0L, var reasoning: Long = 0L) {
            fun add(r: JSONObject) {
                calls++
                val out = r.optString("outcome")
                if (out == "成功" || out.startsWith("降级")) ok++
                input += r.optLong("input_tokens")
                cached += r.optLong("cached_tokens")
                cacheWrite += r.optLong("cache_write_tokens")
                output += r.optLong("output_tokens")
                reasoning += r.optLong("reasoning_tokens")
            }
            fun totalTok() = input + output
            fun line() = "调用 $calls（成功 $ok）  输入 $input（缓存命中 $cached / ${pct(cached, input)}，写缓存 $cacheWrite）  输出 $output（推理 $reasoning / ${pct(reasoning, output)}）"
        }
        val byCat = mapOf("comm" to Bucket(), "course" to Bucket(), "other" to Bucket())
        val rows = ArrayList<JSONObject>()
        for (r in allCalls) {
            val savedCat = r.optString("category")
            val rc = if (savedCat in listOf("comm", "course", "other")) savedCat else categoryOf(r.optString("task"))
            byCat.getValue(rc).add(r)
            if (catFilter == "all" || rc == catFilter) rows.add(r)
        }
        val total = Bucket()
        val todayB = Bucket()
        val retryFail = Bucket()
        val bgB = Bucket()
        val byTask = LinkedHashMap<String, Bucket>()
        val byModel = LinkedHashMap<String, Bucket>()
        val byDay = java.util.TreeMap<String, Bucket>()
        val reasonMap = LinkedHashMap<String, Int>()
        val largeThr = cfg.optLong("large_context_threshold", 50_000L)
        var largeCount = 0
        var maxLargeIn = 0L
        for (r in rows) {
            total.add(r)
            val dk = r.optString("day")
            if (dk == today) todayB.add(r)
            if (isRetryOrFail(r)) retryFail.add(r)
            val isBg = if (r.has("is_bg")) r.optBoolean("is_bg") else isBgTask(r.optString("task"))
            if (isBg) bgB.add(r)
            byTask.getOrPut(r.optString("task", "模型调用")) { Bucket() }.add(r)
            byModel.getOrPut(r.optString("model", "默认")) { Bucket() }.add(r)
            if (dk.isNotEmpty()) byDay.getOrPut(dk) { Bucket() }.add(r)
            val cr = r.optString("context_reason")
            if (cr.isNotEmpty()) reasonMap[cr] = (reasonMap[cr] ?: 0) + 1
            val inp = r.optLong("input_tokens")
            if (largeThr > 0L && inp >= largeThr) {
                largeCount++
                if (inp > maxLargeIn) maxLargeIn = inp
            }
        }
        val sb = StringBuilder()
        sb.appendLine("视图：$catLabel  |  范围：$windowLabel  |  日志文件：$pathText")
        sb.appendLine(PLUS_NOTE)
        val dailyBudget = cfg.optLong("daily_token_budget", 0L)
        if (dailyBudget > 0L && todayB.totalTok() >= dailyBudget) {
            sb.appendLine("[预警] 今日消耗 ${todayB.totalTok()} tokens，已达软预算 $dailyBudget。")
        }
        if (largeCount > 0) {
            sb.appendLine("[预警] 检测到 $largeCount 次大上下文请求（单次阈值 $largeThr，最高 $maxLargeIn 输入 tokens）。")
        }
        sb.appendLine("今日汇总：${todayB.line()}")
        sb.appendLine("$windowLabel：${total.line()}")
        sb.appendLine("\n【效率与损耗指标】")
        val courseTok = byCat.getValue("course").totalTok()
        if (qCount > 0) {
            sb.appendLine("  单道题平均消耗：${String.format(Locale.US, "%.1f", courseTok.toDouble() / qCount)} tokens/题（样本 $qCount 题）")
        } else {
            sb.appendLine("  单道题平均消耗：暂无完成题目样本")
        }
        if (studySec > 0L) {
            val hrs = studySec / 3600.0
            sb.appendLine("  有效学习小时消耗：${String.format(Locale.US, "%.1f", courseTok / hrs)} tokens/小时（样本 ${String.format(Locale.US, "%.2f", hrs)} 小时）")
        } else {
            sb.appendLine("  有效学习小时消耗：暂无有效学习时长样本")
        }
        sb.appendLine("  重试与失败消耗：${retryFail.totalTok()} tokens（占总 ${pct(retryFail.totalTok(), total.totalTok())}）| ${retryFail.calls} 次（占调用 ${pct(retryFail.calls.toLong(), total.calls.toLong())}）")
        sb.appendLine("  后台任务消耗：${bgB.totalTok()} tokens（占总 ${pct(bgB.totalTok(), total.totalTok())}）| ${bgB.calls} 次（占调用 ${pct(bgB.calls.toLong(), total.calls.toLong())}）")
        val trend = byDay.entries.filter { it.value.input > 0L }.map { (d, b) ->
            d to (b.cached * 100.0 / b.input)
        }
        if (trend.isNotEmpty()) {
            val s = trend.takeLast(7).joinToString("  ") { (d, rate) -> "${d.drop(5)}:${String.format(Locale.US, "%.1f%%", rate)}" }
            val delta = if (trend.size >= 2) String.format(Locale.US, "（首末变化 %+.1fpp）", trend.last().second - trend.first().second) else ""
            sb.appendLine("  缓存命中率趋势：$s$delta")
        }
        if (reasonMap.isNotEmpty()) {
            val labels = mapOf("reused" to "会话复用", "new_session" to "新建会话", "model_changed" to "切换模型",
                "system_changed" to "系统提示变更", "resume_failed" to "续接失败重建", "stateless" to "无状态调用")
            sb.appendLine("  上下文重建/复用诊断：" + reasonMap.entries.sortedByDescending { it.value }.joinToString(" | ") { "${labels[it.key] ?: it.key} ${it.value}" })
        }
        if (catFilter == "all") {
            sb.appendLine("\n【三大类汇总（$windowLabel）】")
            for ((k, title) in listOf("comm" to "沟通", "course" to "课程", "other" to "其他")) {
                val b = byCat.getValue(k)
                if (b.calls > 0 || k != "other") {
                    sb.appendLine("  $title：${pct(b.cached, b.input)} 命中 | 输入 ${b.input} | 输出 ${b.output}（推理 ${b.reasoning}）| ${b.calls} 次")
                }
            }
        }
        if (byTask.isNotEmpty()) {
            sb.appendLine("\n【按模块汇总】")
            byTask.entries.sortedByDescending { it.value.input + it.value.output }.forEach { (k, b) ->
                sb.appendLine("  $k：${pct(b.cached, b.input)} 命中 | 输入 ${b.input} | 输出 ${b.output}（推理 ${b.reasoning}）| ${b.calls} 次")
            }
        }
        if (byModel.isNotEmpty()) {
            sb.appendLine("\n【按模型汇总】")
            byModel.entries.sortedByDescending { it.value.input + it.value.output }.forEach { (k, b) ->
                sb.appendLine("  $k：${pct(b.cached, b.input)} 命中 | 输入 ${b.input} | 输出 ${b.output}（推理 ${b.reasoning}）| ${b.calls} 次")
            }
        }
        if (rows.isEmpty()) {
            sb.appendLine("\n暂无用量记录。")
        } else {
            val tail = rows.takeLast(recentLimit).asReversed()
            sb.appendLine("\n【最近 ${tail.size} 条请求】")
            for (r in tail) {
                val ts = r.optString("ts").drop(5).replace('T', ' ')
                val img = r.optInt("images")
                val imgS = if (img > 0) " ${img}图" else ""
                val sec = String.format(Locale.US, "%.2fs", r.optLong("elapsed_ms") / 1000.0)
                sb.appendLine("  $ts  ${r.optString("task")} · ${r.optString("model")} (${r.optString("effort")})$imgS  入 ${r.optLong("input_tokens")}/缓 ${r.optLong("cached_tokens")}  出 ${r.optLong("output_tokens")}/推 ${r.optLong("reasoning_tokens")}  $sec  ${r.optString("outcome")}")
            }
        }
        return sb.toString().trimEnd()
    }

    fun budget(p: Profile, requested: Int): Int {
        val target = when {
            p.task == "摘要" -> 4096
            p.proof && p.taskEffort == "max" -> 65536
            p.task.startsWith("刷题") && p.taskEffort in listOf("medium", "high") -> 16384
            p.course -> 32768
            p.task.isEmpty() -> requested
            p.requestEffort == "low" -> 4096
            else -> 16384
        }
        return maxOf(requested, target)
    }

    fun scope(p: Profile, endpoint: String) = if (p.requestEffort.isEmpty() && p.task.isEmpty()) endpoint
        else listOf(endpoint, p.protocol, p.model, p.requestEffort, p.preset).joinToString("|")

    private fun actual(body: JSONObject): String {
        val cfg = body.optJSONObject("generationConfig")?.optJSONObject("thinkingConfig")
        return (body.opt("reasoning_effort") ?: body.optJSONObject("reasoning")?.opt("effort")
            ?: body.optJSONObject("output_config")?.opt("effort") ?: cfg?.opt("thinkingLevel")
            ?: cfg?.opt("thinkingBudget") ?: body.optJSONObject("thinking")?.opt("budget_tokens")
            ?: body.optJSONObject("thinking")?.opt("type") ?: "默认").toString()
    }

    private fun lower(p: Profile, body: JSONObject, level: String): JSONObject {
        val next = JSONObject()
        body.keys().forEach { key -> next.put(key, body.get(key)) }
        for (key in listOf("generationConfig", "thinking")) body.optJSONObject(key)?.let { next.put(key, JSONObject(it.toString())) }
        if (level == "default") {
            for (key in listOf("reasoning", "reasoning_effort", "thinking", "output_config")) next.remove(key)
            next.optJSONObject("generationConfig")?.remove("thinkingConfig")
        } else if (next.has("max_output_tokens")) next.put("reasoning", JSONObject().put("effort", level))
        else p.copy(effort = level).applyEffort(next)
        return next
    }

    fun dispatch(p: Profile, original: JSONObject, send: (JSONObject) -> JSONObject): JSONObject {
        val started = System.nanoTime()
        val route = mutableListOf<String>()
        var body = original
        var level = p.requestEffort
        val limit = body.opt("max_tokens") ?: body.opt("max_completion_tokens") ?: body.opt("max_output_tokens")
            ?: body.optJSONObject("generationConfig")?.opt("maxOutputTokens") ?: "未知"
        val images = Ai.imageLocal.get()?.let { img ->
            val parts = listOf(img) + img.additional
            "图片 " + parts.size + " " + parts.take(8).joinToString { it.dimensions } + " " + p.quality
        }.orEmpty()
        val imagePartsCount = Ai.imageLocal.get()?.let { 1 + it.additional.size } ?: 0
        fun log(outcome: String, tokens: Number? = null, usage: JSONObject? = null) {
            val elapsed = (System.nanoTime() - started) / 1000000
            val now = java.time.LocalTime.now().withNano(0)
            val taskName = p.task.ifEmpty { if (p.course) "课程教学" else "模型调用" }
            append("$now  $taskName · ${p.model.substringBefore('?').take(80)} · ${p.protocol}\n" +
                "目标 ${p.requestEffort.ifEmpty { "自动" }}  发送 ${route.last()}  预算 $limit  推理用量 ${tokens ?: "未知"}  $images  ${elapsed}ms  $outcome")
            recordUsage(taskName, p.model, p.protocol, route.last(), outcome, elapsed, usage, imagePartsCount, isCourse = p.course)
        }
        val key = listOf(p.baseUrl, p.preset, p.protocol, p.model, level, actual(body)) +
            listOf("reasoning", "reasoning_effort", "thinking", "output_config", "generationConfig", "max_output_tokens").filter { body.has(it) }
        val cached = synchronized(this) { routes[key] }
        if (!(p.course && p.strictCourse) && cached != null && cached.first > started) {
            route.add(actual(body))
            level = cached.second
            body = lower(p, body, level)
        }
        var changed = false
        while (true) {
            val sent = actual(body)
            route.add(sent)
            val result = try { send(body) } catch (e: AiError) {
                val msg = e.message.orEmpty()
                val compatible = e.kind == "http" && (msg.startsWith("服务商返回 400") || msg.startsWith("服务商返回 422")) &&
                    fields.containsMatchIn(msg) && rejected.containsMatchIn(msg) && !excluded.containsMatchIn(msg)
                val strict = p.course && p.strictCourse
                if (!compatible || strict || level == "default" || sent == "默认") {
                    log(if (strict && compatible) "严格模式拒绝降级" else "失败")
                    throw e
                }
                level = if (level in listOf("max", "xhigh")) "high" else "default"
                var next = lower(p, body, level)
                if (actual(next) == sent) {
                    level = "default"
                    next = lower(p, body, level)
                }
                body = next
                changed = true
                continue
            }
            if (changed && !result.has("error")) synchronized(this) {
                if (routes.size >= 128) routes.remove(routes.keys.first())
                routes[key] = (started + 600_000_000_000L) to level
            }
            val usage = result.optJSONObject("usage") ?: result.optJSONObject("usageMetadata")
            val details = usage?.optJSONObject("completion_tokens_details") ?: usage?.optJSONObject("output_tokens_details")
            val count = details?.opt("reasoning_tokens") ?: usage?.opt("thoughtsTokenCount")
            log(if (route.size == 1) "成功" else "降级 " + route.joinToString("→"), count as? Number, usage = usage)
            return result
        }
    }
}
