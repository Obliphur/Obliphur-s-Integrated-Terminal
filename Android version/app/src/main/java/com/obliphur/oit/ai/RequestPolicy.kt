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
            .put("usage_version", 2)
            .put("protocol", protocol.take(20))
            .put("effort", effort.ifEmpty { "默认" }.take(24))
            .put("images", images.coerceAtLeast(0))
            .put("elapsed_ms", elapsedMs.coerceAtLeast(0L))
            .put("outcome", outcome.take(60))
            .put("input_tokens", u[0])
            .put("cached_tokens", u[1])
            .put("cache_write_tokens", u[2])
            .put("output_tokens", u[3])
            .put("reasoning_tokens", u[4])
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

    internal fun usageReport(days: Int = 7, recentLimit: Int = 40, category: String = "all", file: File? = usageFile()): String {
        val catFilter = if (category in listOf("all", "comm", "course")) category else "all"
        val catLabel = when (catFilter) { "comm" -> "沟通"; "course" -> "课程"; else -> "总" }
        val pathText = file?.absolutePath ?: "未初始化"
        if (file == null || !file.isFile) {
            return "视图：$catLabel  |  日志文件：$pathText\n暂无用量记录。"
        }
        val cutoff = if (days > 0) LocalDate.now().minusDays((days - 1).toLong()).toString() else ""
        val today = LocalDate.now().toString()
        val allRows = ArrayList<JSONObject>()
        synchronized(usageLock) {
            runCatching {
                file.forEachLine(Charsets.UTF_8) { line ->
                    val trimmed = line.trim()
                    if (trimmed.isEmpty()) return@forEachLine
                    val obj = runCatching { JSONObject(trimmed) }.getOrNull() ?: return@forEachLine
                    if (cutoff.isNotEmpty() && obj.optString("day") < cutoff) return@forEachLine
                    if (!obj.has("usage_version") && obj.optString("protocol") == "gemini") {
                        obj.put("output_tokens", obj.optLong("output_tokens") + obj.optLong("reasoning_tokens"))
                    }
                    allRows.add(obj)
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
            fun line() = "调用 $calls（成功 $ok）  输入 $input（缓存命中 $cached / ${pct(cached, input)}，写缓存 $cacheWrite）  输出 $output（推理 $reasoning / ${pct(reasoning, output)}）"
        }
        val byCat = mapOf("comm" to Bucket(), "course" to Bucket(), "other" to Bucket())
        val rows = ArrayList<JSONObject>()
        for (r in allRows) {
            val savedCat = r.optString("category")
            val rc = if (savedCat in listOf("comm", "course", "other")) savedCat else categoryOf(r.optString("task"))
            byCat.getValue(rc).add(r)
            if (catFilter == "all" || rc == catFilter) rows.add(r)
        }
        val total = Bucket()
        val todayB = Bucket()
        val byTask = LinkedHashMap<String, Bucket>()
        val byModel = LinkedHashMap<String, Bucket>()
        for (r in rows) {
            total.add(r)
            if (r.optString("day") == today) todayB.add(r)
            byTask.getOrPut(r.optString("task", "模型调用")) { Bucket() }.add(r)
            byModel.getOrPut(r.optString("model", "默认")) { Bucket() }.add(r)
        }
        val sb = StringBuilder()
        sb.appendLine("视图：$catLabel  |  日志文件：$pathText")
        sb.appendLine("今日汇总：${todayB.line()}")
        sb.appendLine("近 $days 天：${total.line()}")
        if (catFilter == "all") {
            sb.appendLine("\n【三大类汇总（近 $days 天）】")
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
