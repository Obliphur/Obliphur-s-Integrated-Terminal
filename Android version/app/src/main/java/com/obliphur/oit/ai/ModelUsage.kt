package com.obliphur.oit.ai

import org.json.JSONObject

/** 账本和回调共享协议解析；没有被服务商确认的数值不能参与缓存分母。 */
internal data class ModelUsage(
    val input: Long?, val cached: Long?, val write: Long, val output: Long?, val reasoning: Long,
) {
    companion object {
        private fun JSONObject.count(key: String): Long? = when (val n = opt(key)) {
            is Int -> n.toLong()
            is Long -> n
            else -> null
        }?.takeIf { it >= 0L }

        fun parse(u: JSONObject?): ModelUsage {
            if (u == null) return ModelUsage(null, null, 0, null, 0)
            val gemini = u.has("promptTokenCount") || u.has("candidatesTokenCount") || u.has("thoughtsTokenCount")
            val read = u.count("cache_read_input_tokens")
            val write = u.count("cache_creation_input_tokens") ?: 0L
            val input = when {
                gemini -> u.count("promptTokenCount")
                u.has("input_tokens") -> u.count("input_tokens")?.let { base ->
                    if (u.has("cache_read_input_tokens") && read == null ||
                        u.has("cache_creation_input_tokens") && u.count("cache_creation_input_tokens") == null) null
                    else runCatching { Math.addExact(Math.addExact(base, read ?: 0L), write) }.getOrNull()
                }
                else -> u.count("prompt_tokens")
            }
            val cached = when {
                gemini -> u.count("cachedContentTokenCount")
                u.has("cache_read_input_tokens") -> read
                u.has("prompt_cache_hit_tokens") -> u.count("prompt_cache_hit_tokens")
                else -> u.optJSONObject("input_tokens_details")?.count("cached_tokens")
                    ?: u.optJSONObject("prompt_tokens_details")?.count("cached_tokens")
                    ?: u.count("cached_input_tokens") ?: u.count("cached_tokens")
            }?.takeIf { input != null && it <= input }
            val reasoning = u.count("thoughtsTokenCount") ?: u.optJSONObject("output_tokens_details")?.count("reasoning_tokens")
                ?: u.optJSONObject("completion_tokens_details")?.count("reasoning_tokens") ?: 0L
            val output = if (gemini) {
                if (!u.has("candidatesTokenCount") && !u.has("thoughtsTokenCount")) null
                else runCatching { Math.addExact(u.count("candidatesTokenCount") ?: 0L, reasoning) }.getOrNull()
            } else u.count("output_tokens") ?: u.count("completion_tokens")
            return ModelUsage(input, cached, write, output, reasoning)
        }
    }
}

/** 仅记住明确拒绝过的能力；不额外请求探测，十分钟后自然恢复。 */
internal class RejectedCapabilities(private val now: () -> Long = System::nanoTime) {
    private val entries = LinkedHashMap<String, Long>()
    @Synchronized fun add(key: String) {
        if (entries.size >= 128) entries.remove(entries.keys.first())
        entries[key] = now() + 600_000_000_000L
    }
    @Synchronized operator fun contains(key: String): Boolean {
        val expires = entries[key] ?: return false
        if (now() < expires) return true
        entries.remove(key)
        return false
    }
    @Synchronized fun remove(key: String) { entries.remove(key) }
    @Synchronized fun clear() = entries.clear()
}
