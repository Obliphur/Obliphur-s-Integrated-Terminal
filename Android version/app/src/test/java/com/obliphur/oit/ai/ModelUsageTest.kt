package com.obliphur.oit.ai

import java.nio.file.Files
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

/** 全部请求由本地函数返回，不读取用户配置或联系模型。 */
class ModelUsageTest {
    private val p = Profile("custom", "https://example.invalid", "openai", "A", "secret", configId = "one")
    private val hit = JSONObject("""{"input_tokens":1000,"output_tokens":5,"input_tokens_details":{"cached_tokens":800}}""")

    @Test fun unknownAndZeroStayDistinct() {
        assertEquals(1000L to 800L, Ai.usageOf(JSONObject().put("usage", hit)))
        assertEquals(null to null, Ai.usageOf(JSONObject()))
        for (v in listOf(-1, 1001, 1.5, true, "50", JSONObject.NULL)) {
            val raw = JSONObject().put("prompt_tokens", 1000).put("prompt_cache_hit_tokens", v)
            assertEquals(1000L to null, Ai.usageOf(JSONObject().put("usage", raw)))
        }
        val dir = Files.createTempDirectory("oit-meter").toFile()
        try {
            val file = dir.resolve("test.jsonl")
            listOf(hit, JSONObject().put("input_tokens", 1000).put("cached_tokens", 0),
                JSONObject().put("prompt_tokens", 8000), null).forEach {
                RequestPolicy.recordUsage("课程", "A", "openai", "", "成功", 10, it, 0, file = file)
            }
            val report = RequestPolicy.usageReport(file = file)
            assertTrue(report, "缓存命中 40.0%，覆盖 20.0%" in report && "未计量 1 次" in report)
            val legacy = JSONObject().put("input_tokens", 7000).put("cached_tokens", 0)
            file.appendText(legacy.toString() + "\n")
            val old = RequestPolicy.usageReport(days = 0, file = file)
            assertTrue(old, "缓存命中 40.0%" in old)
        } finally { dir.deleteRecursively() }
    }

    @Test fun traceCoversRetriesTimingAndNestedCalls() {
        val dir = Files.createTempDirectory("oit-trace").toFile()
        try {
            val file = dir.resolve("test.jsonl")
            val profile = p.copy(task = "刷题讲解", taskEffort = "high")
            val callbacks = mutableListOf<Pair<Long?, Long?>>()
            RequestPolicy.call(profile, file) {
                Thread.sleep(15)
                RequestPolicy.dispatch(profile, JSONObject().put("reasoning_effort", "high"), { i, c -> callbacks.add(i to c) }) {
                    if (it.has("reasoning_effort")) throw AiError("http", "服务商返回 400: unsupported reasoning_effort")
                    RequestPolicy.firstDelta()
                    JSONObject().put("usage", hit)
                }
                RequestPolicy.call(p) {
                    RequestPolicy.dispatch(p, JSONObject()) { JSONObject().put("usage", hit) }
                }
            }
            val rows = file.readLines().map { JSONObject(it) }
            assertEquals(listOf(1000L to 800L), callbacks)
            assertEquals(4, rows.size)
            assertTrue(rows.all { it.optString("module") == "practice" })
            assertEquals(1, rows.map { it.getString("call_id") }.distinct().size)
            assertEquals(3, rows.take(3).map { it.getString("attempt_id") }.distinct().size)
            assertEquals(2, rows.take(3).map { it.getString("request_id") }.distinct().size)
            assertTrue(rows[1].getBoolean("is_retry"))
            assertTrue(rows.last().getLong("first_ms") >= 10L && rows.last().getLong("elapsed_ms") >= 10L)
            assertFalse(file.readText().contains("secret"))
            // 重复写入同一尝试或完整计时，不重复计量；不同尝试仍保留。
            file.appendText(rows[1].toString() + System.lineSeparator() + rows.last().toString() + System.lineSeparator())
            val report = RequestPolicy.usageReport(file = file, category = "practice")
            assertTrue(report, "完整调用 1 次" in report && "调用 3（成功 2）" in report)
            RequestPolicy.recordUsage("日常沟通", "A", "openai", "", "成功", 1, hit, 0, file = file)
            assertTrue(RequestPolicy.clearUsage(file, category = "practice"))
            assertEquals("日常沟通", JSONObject(file.readLines().single()).getString("task"))
        } finally { RequestPolicy.recent(true); dir.deleteRecursively() }
    }

    @Test fun memoryAvoidsAnthropicWriteMarkersOnly() {
        val memory = p.copy(protocol = "anthropic", module = "memory")
        val history = listOf("user" to "一", "assistant" to "二", "user" to "三")
        fun body(profile: Profile) = Ai.buildBody(profile, "固定规则", history, 4096, 0.2, true, true, false)
        assertFalse(Ai.cachePlan(memory).explicit)
        val raw = body(memory)
        assertEquals("固定规则", raw.getString("system"))
        assertFalse("cache_control" in raw.toString())
        val tools = ToolProtocol.applyBody(raw, memory.protocol, history, false, profile = memory)
        assertFalse("cache_control" in tools.toString())
        assertTrue("cache_control" in body(memory.copy(module = "comm")).toString())
        assertTrue(body(memory.copy(protocol = "openai", family = "chatgpt")).has("prompt_cache_key"))
    }

    @Test fun capabilitiesAreScopedAndExpire() {
        var now = 0L
        val rejected = RejectedCapabilities { now }
        val key = RequestPolicy.scope(p, p.baseUrl)
        rejected.add(key)
        assertTrue(key in rejected)
        assertFalse(RequestPolicy.scope(p.copy(model = "B"), p.baseUrl) in rejected)
        assertFalse(RequestPolicy.scope(p.copy(configId = "two"), p.baseUrl) in rejected)
        assertFalse(RequestPolicy.transportError("服务商返回 400 unsupported cache_control quota"))
        assertFalse(RequestPolicy.transportError("服务商返回 400 invalid api_key for prompt_cache_key"))
        assertFalse(RequestPolicy.transportError("服务商返回 400 max_tokens too high for context window"))
        assertTrue(RequestPolicy.transportError("服务商返回 400 max_tokens too large"))
        assertTrue(RequestPolicy.transportError("服务商返回 422 unsupported include_usage"))
        now += 601_000_000_000L
        assertFalse(key in rejected)
    }
}
