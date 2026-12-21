package com.obliphur.oit.ai

import org.json.JSONObject
import java.util.ArrayDeque
import java.util.Locale

/** 每次只重试当前请求，诊断不保留正文、图片、密钥或服务地址。 */
internal object RequestPolicy {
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
        fun log(outcome: String, tokens: Number? = null) {
            val elapsed = (System.nanoTime() - started) / 1000000
            val now = java.time.LocalTime.now().withNano(0)
            append("$now  ${p.task.ifEmpty { if (p.course) "课程教学" else "模型调用" }} · ${p.model.substringBefore('?').take(80)} · ${p.protocol}\n" +
                "目标 ${p.requestEffort.ifEmpty { "自动" }}  发送 ${route.last()}  预算 $limit  推理用量 ${tokens ?: "未知"}  $images  ${elapsed}ms  $outcome")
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
            log(if (route.size == 1) "成功" else "降级 " + route.joinToString("→"), count as? Number)
            return result
        }
    }
}
