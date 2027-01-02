package com.obliphur.oit.core

import com.obliphur.oit.ai.Ai
import com.obliphur.oit.ai.AiError
import com.obliphur.oit.ai.Profile
import com.obliphur.oit.ai.RequestPolicy
import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

/** 校验三种原生协议的调用关联、普通正文隔离及控制字段结算。 */
class ToolProtocolTest {
    @Test fun geminiUsageIncludesThoughtsOnce() {
        val file = java.io.File.createTempFile("usage", ".jsonl")
        try {
            file.writeText("""{"protocol":"gemini","output_tokens":100,"reasoning_tokens":900}""" + "\n")
            val usage = JSONObject().put("candidatesTokenCount", 100).put("thoughtsTokenCount", 900)
            RequestPolicy.recordUsage("课程", "test", "gemini", "high", "成功", 1L, usage, 0, file = file)
            val report = RequestPolicy.usageReport(days = 0, file = file)
            assertTrue(report, report.contains("输出 2000（推理 1800 / 90.0%）"))
            assertTrue(report, report.contains("不等同于官方 Plus 剩余额度"))
        } finally {
            file.delete()
            java.io.File(file.parentFile, "ai_usage_settings.json").delete()
        }
    }

    @Test fun usageReportTracksEfficiencyAndCycleWarnings() {
        val dir = java.nio.file.Files.createTempDirectory("oit-usage-v3").toFile()
        val file = java.io.File(dir, "ai_usage.jsonl")
        try {
            RequestPolicy.saveUsageSettings(JSONObject().put("cycle_mode", "days").put("cycle_days", 7)
                .put("daily_token_budget", 1000L).put("large_context_threshold", 600L), file = file)
            val u1 = JSONObject().put("input_tokens", 700).put("output_tokens", 100)
                .put("input_tokens_details", JSONObject().put("cached_tokens", 350))
            RequestPolicy.recordUsage("课程", "gpt-5", "cli", "high", "成功", 500L, u1, 0,
                isCourse = true, contextReason = "reused", file = file)
            val u2 = JSONObject().put("prompt_tokens", 300).put("completion_tokens", 50)
            RequestPolicy.recordUsage("记忆整理", "gpt-5", "openai", "low", "失败", 200L, u2, 0,
                contextReason = "system_changed", file = file)
            val today = java.time.LocalDate.now().toString()
            file.appendText(JSONObject().put("usage_version", 3).put("event_type", "question_done").put("day", today).put("qid_hash", "abc").toString() + "\n")
            file.appendText(JSONObject().put("usage_version", 3).put("event_type", "question_done").put("day", today).put("qid_hash", "abc").toString() + "\n")
            file.appendText(JSONObject().put("usage_version", 3).put("event_type", "study_time").put("day", today).put("seconds", 1800).toString() + "\n")
            val report = RequestPolicy.usageReport(cycle = true, file = file)
            assertTrue(report, report.contains("单道题平均消耗：800.0 tokens/题"))
            assertTrue(report, report.contains("有效学习小时消耗：1600.0 tokens/小时"))
            assertTrue(report, report.contains("重试与失败消耗：350 tokens"))
            assertTrue(report, report.contains("后台任务消耗：350 tokens"))
            assertTrue(report, report.contains("会话复用 1"))
            assertTrue(report, report.contains("已达软预算 1000"))
            assertTrue(report, report.contains("检测到 1 次大上下文请求"))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test fun requestBudgetAndStrictFallback() {
        val p = Profile("chatgpt", "", "openai", "gpt-5.2", "private-key", taskEffort = "max", proof = true)
        assertEquals(65536, RequestPolicy.budget(p, 4096))
        val seen = mutableListOf<String>()
        fun simulate(q: Profile) = RequestPolicy.dispatch(q, JSONObject().put("reasoning_effort", "xhigh")) {
            seen.add(it.optString("reasoning_effort", "default"))
            if (it.has("reasoning_effort")) throw AiError("http", "服务商返回 400: unsupported reasoning_effort")
            JSONObject()
        }
        simulate(p)
        assertEquals(listOf("xhigh", "high", "default"), seen)
        seen.clear()
        assertTrue(runCatching { simulate(p.copy(strictCourse = true)) }.exceptionOrNull() is AiError)
        assertEquals(1, seen.size)
        assertFalse(RequestPolicy.recent().contains("private-key"))
        RequestPolicy.recent(true)
    }

    private fun response(protocol: String, name: String, args: JSONObject): JSONObject = when (protocol) {
        "anthropic" -> JSONObject().put("content", JSONArray()
            .put(JSONObject().put("type", "thinking").put("thinking", "hidden").put("signature", "sig"))
            .put(JSONObject().put("type", "tool_use").put("id", "call_1").put("name", name).put("input", args)))
        "gemini" -> JSONObject().put("candidates", JSONArray().put(JSONObject().put("content", JSONObject().put("role", "model").put("parts", JSONArray()
            .put(JSONObject().put("functionCall", JSONObject().put("name", name).put("args", args).put("id", "call_1")).put("thoughtSignature", "signed"))))))
        else -> JSONObject().put("choices", JSONArray().put(JSONObject().put("message", JSONObject().put("role", "assistant").put("content", JSONObject.NULL)
            .put("reasoning_content", "hidden").put("tool_calls", JSONArray().put(JSONObject().put("type", "function").put("id", "call_1")
                .put("function", JSONObject().put("name", name).put("arguments", args.toString())))))))
    }

    private fun call(name: String, args: JSONObject, protocol: String = "openai"): String = ToolProtocol.parse(response(protocol, name, args), protocol) { "" }

    private fun multiResponse(protocol: String): JSONObject {
        val first = response(protocol, "oit_query", JSONObject().put("modules", JSONArray().put("timer")))
        val second = response(protocol, "oit_reply", JSONObject().put("text", "已读取"))
        when (protocol) {
            "anthropic" -> first.getJSONArray("content").put(second.getJSONArray("content").getJSONObject(1))
            "gemini" -> first.getJSONArray("candidates").getJSONObject(0).getJSONObject("content").getJSONArray("parts")
                .put(second.getJSONArray("candidates").getJSONObject(0).getJSONObject("content").getJSONArray("parts").getJSONObject(0))
            else -> first.getJSONArray("choices").getJSONObject(0).getJSONObject("message").getJSONArray("tool_calls")
                .put(second.getJSONArray("choices").getJSONObject(0).getJSONObject("message").getJSONArray("tool_calls").getJSONObject(0))
        }
        return first
    }

    @Test fun readingOfferAllowsEitherSourceQuote() {
        for (protocol in listOf("openai", "anthropic", "gemini")) {
            val direct = ToolProtocol.unpack(call("oit_reading_offer", JSONObject().put("request_statement", "我们现在一起读吧。"), protocol))!!.getJSONObject("arguments")
            assertEquals("", direct.optString("free_statement"))
            assertEquals("我们现在一起读吧。", direct.optString("request_statement"))
            val free = ToolProtocol.unpack(call("oit_reading_offer", JSONObject().put("free_statement", "我现在有空。"), protocol))!!.getJSONObject("arguments")
            assertEquals("我现在有空。", free.optString("free_statement"))
            assertEquals("", free.optString("request_statement"))
        }
    }

    @Test fun nativeRoundTrip() {
        for (protocol in listOf("openai", "anthropic", "gemini")) {
            val query = call("oit_query", JSONObject().put("modules", JSONArray().put("timer")), protocol)
            assertEquals(listOf("timer"), CommText.infoTags(query))
            val body = JSONObject().put("messages", JSONArray().put(JSONObject().put("role", "system").put("content", "system")))
                .put("systemInstruction", JSONObject().put("parts", JSONArray()))
            ToolProtocol.applyBody(body, protocol, listOf("user" to "查询", "assistant" to query, "user" to "真实结果"), false)
            val history = body.getJSONArray(if (protocol == "gemini") "contents" else "messages")
            val result = history.getJSONObject(history.length() - 1)
            val original = history.getJSONObject(history.length() - 2)
            when (protocol) {
                "openai" -> {
                    assertEquals("tool", result.getString("role"))
                    assertEquals("call_1", result.getString("tool_call_id"))
                    assertEquals("hidden", original.getString("reasoning_content"))
                    assertEquals(false, body.getBoolean("parallel_tool_calls"))
                }
                "anthropic" -> {
                    assertEquals("call_1", result.getJSONArray("content").getJSONObject(0).getString("tool_use_id"))
                    assertEquals("sig", original.getJSONArray("content").getJSONObject(0).getString("signature"))
                }
                else -> {
                    assertEquals("oit_query", result.getJSONArray("parts").getJSONObject(0).getJSONObject("functionResponse").getString("name"))
                    assertEquals("call_1", result.getJSONArray("parts").getJSONObject(0).getJSONObject("functionResponse").getString("id"))
                    assertEquals("signed", original.getJSONArray("parts").getJSONObject(0).getString("thoughtSignature"))
                    assertFalse("Gemini 不应发送 OpenAI 的 parallel_tool_calls 字段", body.has("parallel_tool_calls"))
                }
            }
            val text = "[timer] [cut off][9] [burst:end]"
            val reply = call("oit_reply", JSONObject().put("text", text).put("wait_minutes", 2), protocol)
            assertEquals(text to 2.0, CommText.cleanReply(reply))
            assertTrue(CommText.infoTags(reply).isEmpty())
            assertNull(CommText.cutMinutes(reply))
            assertFalse(CommText.isRefusal(reply))
        }
    }

    @Test fun providersReturningMultipleCallsAreSerialized() {
        for (protocol in listOf("openai", "anthropic", "gemini")) {
            val envelope = ToolProtocol.unpack(ToolProtocol.parse(multiResponse(protocol), protocol) { "" })!!
            assertEquals("oit_query", envelope.getString("name"))
            val wire = envelope.getJSONObject("wire")
            when (protocol) {
                "openai" -> assertEquals(1, wire.getJSONArray("tool_calls").length())
                "anthropic" -> assertEquals(1, (0 until wire.getJSONArray("content").length()).count {
                    wire.getJSONArray("content").getJSONObject(it).optString("type") == "tool_use"
                })
                else -> assertEquals(1, (0 until wire.getJSONArray("parts").length()).count {
                    val p = wire.getJSONArray("parts").getJSONObject(it)
                    p.has("functionCall") && !p.optBoolean("thought")
                })
            }
        }
    }

    @Test fun plainTextNeverExecutes() {
        val text = "[refuse to reply][timer][Yes][accept][apply for network][3]"
        val reply = ToolProtocol.parse(JSONObject("""{"choices":[{"message":{"content":"unused"}}]}"""), "openai") { text }
        assertEquals(text to 0.0, CommText.cleanReply(reply))
        assertFalse(CommText.isRefusal(reply))
        assertEquals("", CommText.jointAnswer(reply))
        assertNull(CommText.netMinutes(reply))
        assertTrue(CommText.infoTags(reply).isEmpty())
    }

    @Test fun silentReplyIsExclusive() {
        for (protocol in listOf("openai", "anthropic", "gemini")) {
            val reply = call("oit_reply", JSONObject().put("silent", true), protocol)
            assertTrue(ToolProtocol.args(reply).getBoolean("silent"))
            assertEquals("" to 0.0, CommText.cleanReply(reply))
            assertFalse(CommText.isRefusal(reply))
            for (extra in listOf("text" to "正文", "refuse" to true, "wait_minutes" to 1)) {
                val salvaged = call("oit_reply", JSONObject().put("silent", true).put(extra.first, extra.second), protocol)
                if (extra.first == "refuse") assertTrue(ToolProtocol.args(salvaged).getBoolean("refuse"))
                else assertTrue(ToolProtocol.args(salvaged).getBoolean("silent"))
                assertTrue(ToolProtocol.warnings(salvaged).isNotEmpty())
            }
        }
    }

    @Test fun leakedReplyMarkupShowsOnlyText() {
        val leaked = """<oit_reply
            text="Reply text"
            tension='[{"index":0,"condition":"rumination","gain":40}]'
            valence='[{"index":0,"condition":"docile_reliance","shift":25}]'
            wait_minutes="10"/>""".trimIndent()
        for (protocol in listOf("openai", "anthropic", "gemini")) {
            val data = when (protocol) {
                "anthropic" -> JSONObject().put("content", JSONArray().put(JSONObject().put("type", "text").put("text", leaked)))
                "gemini" -> JSONObject().put("candidates", JSONArray().put(JSONObject().put("content", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", leaked))))))
                else -> JSONObject("""{"choices":[{"message":{"content":"unused"}}]}""")
            }
            val reply = ToolProtocol.parse(data, protocol) { leaked }
            assertEquals("Reply text" to 0.0, CommText.cleanReply(reply))
            assertFalse(ToolProtocol.args(reply).has("tension"))
            assertFalse(ToolProtocol.args(reply).has("valence"))
            assertNull(CommText.netMinutes(reply))
            val native = call("oit_reply", JSONObject().put("text", leaked).put("wait_minutes", 2), protocol)
            assertEquals("Reply text" to 2.0, CommText.cleanReply(native))
        }
        val text = "<oit_reply wait_minutes='10' text='a > b\n[normal text]' />"
        val reply = ToolProtocol.parse(JSONObject("""{"choices":[{"message":{}}]}"""), "openai") { text }
        assertEquals("a > b\n[normal text]" to 0.0, CommText.cleanReply(reply))
    }

    @Test fun rejectInvalidArguments() {
        for ((name, args) in listOf(
            "unknown" to JSONObject(),
            "oit_reply" to JSONObject().put("network_minutes", true),
            "oit_query" to JSONObject().put("modules", JSONArray().put("private_data")),
            "oit_joint_select" to JSONObject().put("terms", JSONArray().put(1.5)),
            "oit_reply" to JSONObject().put("run_shell", "anything")
        )) {
            try { call(name, args); fail("未拒绝非法参数: $name $args") } catch (_: AiError) { }
        }
        val declared = ToolProtocol.declarations("openai", false)
        assertFalse((0 until declared.length()).any { declared.getJSONObject(it).getJSONObject("function").getString("name") == "oit_search" })
        assertTrue((0 until declared.length()).any { declared.getJSONObject(it).getJSONObject("function").getString("name") == "oit_music_catalog" })
        assertTrue((0 until declared.length()).any { declared.getJSONObject(it).getJSONObject("function").getString("name") == "oit_music_select" })
        assertTrue((0 until declared.length()).any { declared.getJSONObject(it).getJSONObject("function").getString("name") == "oit_music_generate_midi" })
        val noRead = ToolProtocol.declarations("openai", false, readingTools = false, answerImage = false)
        val noReadNames = (0 until noRead.length()).map { noRead.getJSONObject(it).getJSONObject("function").getString("name") }.toSet()
        assertFalse(noReadNames.any { it in setOf("oit_reading_acquire", "oit_reading_books", "oit_reading_page", "oit_reading_comment", "oit_reading_end", "oit_answer_image") })
        assertTrue(setOf("oit_reading_offer", "oit_reading_memory").all { it in noReadNames })
    }

    @Test fun lenientOitReplySanitization() {
        val reply = call("oit_reply", JSONObject()
            .put("text", "好呀")
            .put("unknown_field", "drop")
            .put("answer", "")
            .put("wait_minutes", "5")
            .put("network_minutes", 31)
            .put("sleep_delay_minutes", 12.0)
            .put("offenses", JSONArray().put(JSONObject().put("index", 1).put("action", "ADD").put("reason", "迟到")))
            .put("tension", JSONArray()
                .put(JSONObject().put("index", 0).put("condition", "bad").put("gain", 5))
                .put(JSONObject().put("index", 1).put("condition", "rumination").put("gain", 99)))
        )
        val args = ToolProtocol.args(reply)
        assertEquals("好呀" to 5.0, CommText.cleanReply(reply))
        assertFalse(args.has("unknown_field"))
        assertFalse(args.has("answer"))
        assertEquals(30.0, args.getDouble("network_minutes"), 0.01)
        assertEquals(12, args.getInt("sleep_delay_minutes"))
        assertEquals("", args.getJSONArray("offenses").getJSONObject(0).getString("target"))
        assertEquals(40, args.getJSONArray("tension").getJSONObject(0).getInt("gain"))
        assertEquals(1, args.getJSONArray("tension").length())
        val warns = ToolProtocol.warnings(reply)
        assertTrue(warns.any { "unknown_field" in it })
    }

    @Test fun geminiFallbackPlainText() {
        val data = JSONObject().put("candidates", JSONArray().put(
            JSONObject().put("content", JSONObject().put("role", "model").put("parts", JSONArray()
                .put(JSONObject().put("text", "<thought>思考</thought>直接回复正文"))))
        ))
        try {
            Ai.geminiText(data)
            fail("默认应要求 <oit_final>")
        } catch (_: AiError) { }
        assertEquals("直接回复正文", Ai.geminiText(data, fallbackPlain = true))
    }

    @Test fun structuredTensionOnly() {
        val reply = call("oit_reply", JSONObject().put("text", "[burst:end]")
            .put("tension", JSONArray().put(JSONObject().put("index", 1).put("condition", "other").put("gain", 4))))
        assertEquals(listOf("other" to 4), CommInteraction.modelEvents(reply, 1, true, conditions = setOf("other")))
        assertFalse(ToolProtocol.args(CommInteraction.cleanTension(reply)).has("tension"))
        for (removedField in listOf("user_adult", "end_burst")) {
            val salvaged = call("oit_reply", JSONObject().put("text", "ok").put(removedField, true))
            assertFalse(ToolProtocol.args(salvaged).has(removedField))
            assertEquals("ok", ToolProtocol.text(salvaged))
            assertTrue(ToolProtocol.warnings(salvaged).any { removedField in it })
            try {
                call("oit_reply", JSONObject().put(removedField, true))
                fail("仅含已移除字段 $removedField 时应被拒绝")
            } catch (_: AiError) { }
        }
        assertEquals(0L, CommInteraction(burstUntil = 123L).settle(123L).burstUntil)
        assertTrue("USER_ADULT=UNKNOWN" in CommInteraction().note(0, false, userAdult = false))
        assertTrue("USER_ADULT=YES" in CommInteraction().note(0, false, userAdult = true))
    }

    @Test fun applyBodyPreservesThreadLocalImageAcrossToolRounds() {
        for (protocol in listOf("openai", "anthropic", "gemini")) {
            val query = call("oit_query", JSONObject().put("modules", JSONArray().put("timer")), protocol)
            val body = JSONObject().put("messages", JSONArray().put(JSONObject().put("role", "system").put("content", "system")))
                .put("systemInstruction", JSONObject().put("parts", JSONArray()))
            Ai.imageLocal.set(Ai.ImagePart("image/png", "AA=="))
            try {
                ToolProtocol.applyBody(body, protocol, listOf("user" to "看图", "assistant" to query, "user" to "{\"ok\":true}"), false)
            } finally {
                Ai.imageLocal.remove()
            }
            val arr = body.getJSONArray(if (protocol == "gemini") "contents" else "messages")
            val userMsg = arr.getJSONObject(if (protocol == "openai") 1 else 0)
            val content = userMsg.getJSONArray(if (protocol == "gemini") "parts" else "content")
            when (protocol) {
                "gemini" -> assertTrue(content.getJSONObject(0).has("inlineData"))
                "anthropic" -> assertEquals("image", content.getJSONObject(0).getString("type"))
                else -> assertEquals("image_url", content.getJSONObject(0).getString("type"))
            }
        }
    }

    @Test fun openAiReasoningModelsUseMaxCompletionTokens() {
        for (model in listOf("o3-mini", "gpt-5", "openai/o4-mini")) {
            val p = Profile(provider = "chatgpt", baseUrl = "https://api.openai.com/v1",
                protocol = "openai", model = model, apiKey = "k", family = "chatgpt")
            val body = Ai.buildBody(p, "sys", listOf("user" to "hi"), 2048, 0.8, true, false, false)
            assertEquals(2048, body.getInt("max_completion_tokens"))
            assertFalse(body.has("max_tokens"))
            assertFalse(body.has("temperature"))
        }
    }

    @Test fun streamPreservesThinkingSignaturesAndHandlesNullDeltas() {
        val server = java.net.ServerSocket(0, 0, java.net.InetAddress.getByName("127.0.0.1"))
        val currentPayload = java.util.concurrent.atomic.AtomicReference("")
        val worker = Thread {
            while (!server.isClosed) {
                val sock = try { server.accept() } catch (_: Exception) { break }
                try {
                    val reader = sock.getInputStream().bufferedReader(Charsets.UTF_8)
                    var contentLen = 0
                    while (true) {
                        val line = reader.readLine() ?: break
                        if (line.isEmpty()) break
                        if (line.lowercase().startsWith("content-length:")) {
                            contentLen = line.substringAfter(":").trim().toIntOrNull() ?: 0
                        }
                    }
                    if (contentLen > 0) {
                        val buf = CharArray(contentLen)
                        var read = 0
                        while (read < contentLen) {
                            val n = reader.read(buf, read, contentLen - read)
                            if (n <= 0) break
                            read += n
                        }
                    }
                    val bodyBytes = currentPayload.get().toByteArray(Charsets.UTF_8)
                    val header = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nContent-Length: ${bodyBytes.size}\r\nConnection: close\r\n\r\n"
                    sock.getOutputStream().use { out ->
                        out.write(header.toByteArray(Charsets.UTF_8))
                        out.write(bodyBytes)
                        out.flush()
                    }
                } catch (_: Exception) {
                } finally {
                    runCatching { sock.close() }
                }
            }
        }.apply { isDaemon = true; start() }
        val base = "http://127.0.0.1:${server.localPort}"
        try {
            // 1. OpenAI SSE: null content/name/id, repeated id, reasoning_content, and parallel tool preview guard
            currentPayload.set(listOf(
                """data: {"choices":[{"delta":{"content":null,"reasoning_content":"深度","tool_calls":[{"index":0,"id":"call_1","function":{"name":"oit_query","arguments":"{\"modules\":"}}]},"finish_reason":null}]}""",
                """data: {"choices":[{"delta":{"content":null,"reasoning_content":"思考","tool_calls":[{"index":0,"id":"call_1","function":{"name":null,"arguments":"[\"timer\"]}"}},{"index":1,"id":"call_2","function":{"name":"oit_reply","arguments":"{\"text\":\"不应预览\"}"}}]},"finish_reason":null}]}""",
                """data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}""",
                """data: [DONE]"""
            ).joinToString("\n") + "\n")
            val preview = StringBuilder()
            val pOpenAi = Profile(provider = "custom", baseUrl = base, protocol = "openai", model = "m", apiKey = "", family = "deepseek")
            val oa = Ai.sendStream(pOpenAi, JSONObject().put("tools", JSONArray().put(1)), 5000, { preview.append(it) })
            val oaMsg = oa.getJSONArray("choices").getJSONObject(0).getJSONObject("message")
            assertEquals("", oaMsg.getString("content"))
            assertEquals("深度思考", oaMsg.getString("reasoning_content"))
            val tc0 = oaMsg.getJSONArray("tool_calls").getJSONObject(0)
            assertEquals("call_1", tc0.getString("id"))
            assertEquals("oit_query", tc0.getJSONObject("function").getString("name"))
            assertEquals("", preview.toString())

            // 2. Anthropic SSE: thinking_delta + signature_delta
            currentPayload.set(listOf(
                "event: message_start",
                """data: {"type":"message_start","message":{"usage":{"input_tokens":10}}}""",
                "",
                "event: content_block_start",
                """data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}""",
                "",
                "event: content_block_delta",
                """data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"先想"}}""",
                "",
                "event: content_block_delta",
                """data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"sig_123"}}""",
                "",
                "event: content_block_start",
                """data: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"call_a","name":"oit_query","input":{}}}""",
                "",
                "event: content_block_delta",
                """data: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\"modules\":[\"timer\"]}"}}""",
                "",
                "event: message_delta",
                """data: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":5}}""",
                "",
                "event: message_stop",
                """data: {"type":"message_stop"}""",
                ""
            ).joinToString("\n") + "\n")
            val pAnth = Profile(provider = "custom", baseUrl = base, protocol = "anthropic", model = "m", apiKey = "", family = "claude")
            val anth = Ai.sendStream(pAnth, JSONObject().put("tools", JSONArray().put(1)), 5000, {})
            val thinkBlock = anth.getJSONArray("content").getJSONObject(0)
            assertEquals("先想", thinkBlock.getString("thinking"))
            assertEquals("sig_123", thinkBlock.getString("signature"))

            // 3. Gemini SSE: thoughtSignature preserved on merged text + data: [DONE] ignored
            currentPayload.set(listOf(
                """data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"thought":true,"text":"想"}]}}]}""",
                """data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"thought":true,"text":"完了","thoughtSignature":"tsig_9"}]}}]}""",
                """data: {"candidates":[{"index":0,"content":{"role":"model","parts":[{"functionCall":{"name":"oit_reply","args":{"text":"好"}}}]},"finishReason":"STOP"}]}""",
                """data: [DONE]"""
            ).joinToString("\n") + "\n")
            val pGem = Profile(provider = "custom", baseUrl = base, protocol = "gemini", model = "m", apiKey = "", family = "gemini")
            val gem = Ai.sendStream(pGem, JSONObject().put("tools", JSONArray().put(1)), 5000, {})
            assertEquals("tsig_9", gem.getJSONArray("candidates").getJSONObject(0).getJSONObject("content").getJSONArray("parts").getJSONObject(0).getString("thoughtSignature"))

            // 4. Anthropic SSE error event preserves upstream error type & message
            currentPayload.set(listOf(
                "event: error",
                """data: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}""",
                ""
            ).joinToString("\n") + "\n")
            try {
                Ai.sendStream(pAnth, JSONObject().put("tools", JSONArray().put(1)), 5000, {})
                fail("应抛出 upstream 错误")
            } catch (e: AiError) {
                assertEquals("upstream", e.kind)
                assertTrue(e.message!!.contains("overloaded_error") && e.message!!.contains("Overloaded"))
            }
        } finally {
            runCatching { server.close() }
            worker.join(1000)
        }
    }

    @Test
    fun reasoningBudgetAndTruncationHandling() {
        val relayGem = Profile(provider = "custom", baseUrl = "https://relay.example/v1", protocol = "openai", model = "gemini-4-neon-xhigh", apiKey = "k", family = "other")
        assertTrue(Ai.effectiveMaxTokens(relayGem, 8192, false) >= 32768)
        assertEquals(8192, Ai.effectiveMaxTokens(Profile(provider = "deepseek", baseUrl = "https://api.deepseek.com", protocol = "openai", model = "deepseek-chat", apiKey = "k", family = "deepseek"), 8192, false))
        val body = Ai.buildBody(relayGem, "sys", listOf("user" to "hi"), 32768, 0.8, cache = true, thinkOff = false, thinkOn = true)
        assertFalse(body.has("thinking"))

        val lenErr = try { Ai.checkFinishReason("openai", "length"); fail("应抛出截断错误"); null } catch (e: AiError) { e }!!
        assertTrue(lenErr.truncated && lenErr.message!!.contains("截断"))
        val filterErr = try { Ai.checkFinishReason("openai", "content_filter"); fail("应抛出拦截错误"); null } catch (e: AiError) { e }!!
        assertFalse(filterErr.truncated)
        assertTrue(filterErr.message!!.contains("拦截"))
        Ai.checkFinishReason("gemini", "TOOL_CALLS")

        val server = java.net.ServerSocket(0)
        val seenTokens = mutableListOf<Int>()
        val worker = Thread {
            while (!server.isClosed) {
                val sock = runCatching { server.accept() }.getOrNull() ?: break
                sock.use { s ->
                    val raw = s.getInputStream()
                    val hdr = StringBuilder()
                    while (!hdr.endsWith("\r\n\r\n")) {
                        val b = raw.read()
                        if (b < 0) break
                        hdr.append(b.toChar())
                    }
                    val len = Regex("Content-Length:\\s*(\\d+)", RegexOption.IGNORE_CASE).find(hdr)?.groupValues?.get(1)?.toInt() ?: 0
                    val bodyBytes = ByteArray(len)
                    var read = 0
                    while (read < len) {
                        val n = raw.read(bodyBytes, read, len - read)
                        if (n <= 0) break
                        read += n
                    }
                    val reqObj = JSONObject(String(bodyBytes, 0, read, Charsets.UTF_8))
                    val mt = reqObj.optInt("max_tokens")
                    seenTokens.add(mt)
                    val respBody = if (seenTokens.size == 1) {
                        """{"choices":[{"message":{"role":"assistant","content":""},"finish_reason":"length"}]}"""
                    } else {
                        """{"choices":[{"message":{"role":"assistant","content":"","tool_calls":[{"id":"c1","type":"function","function":{"name":"oit_reply","arguments":"{\"text\":\"恢复成功\"}"}}]},"finish_reason":"tool_calls"}]}"""
                    }
                    val bytes = respBody.toByteArray(Charsets.UTF_8)
                    val out = s.getOutputStream()
                    out.write("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray())
                    out.write(bytes)
                    out.flush()
                }
            }
        }
        worker.isDaemon = true
        worker.start()
        try {
            val p = Profile(provider = "custom", baseUrl = "http://127.0.0.1:${server.localPort}/v1", protocol = "openai", model = "gemini-4-neon-xhigh", apiKey = "k", family = "other")
            Ai.MAX_TOKENS_REJECT.remove(RequestPolicy.scope(p, Ai.endpoint(p)))
            val reply = ToolProtocol.chat(p, "sys", listOf("user" to "hi"), 8192, 0.8, 5000, cache = false, onUsage = null, think = true, web = false)
            assertEquals("恢复成功", ToolProtocol.text(reply))
            assertEquals(listOf(32768, 65536), seenTokens)
        } finally {
            runCatching { server.close() }
            worker.join(1000)
        }
    }
}
