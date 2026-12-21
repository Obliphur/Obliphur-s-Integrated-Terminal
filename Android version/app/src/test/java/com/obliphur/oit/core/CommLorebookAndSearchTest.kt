package com.obliphur.oit.core

import com.obliphur.oit.ai.AiConfig
import com.obliphur.oit.ai.Profile
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

class CommLorebookAndSearchTest {

    @Test
    fun hybridMemorySearchRecallsSynonymAndFuzzyNgram() {
        val rows = listOf(
            CommMemorySearch.Row("2026-10-01T22:10:00", 1000L, "me", "今晚真的好委屈，忍不住哭了好久", "recent"),
            CommMemorySearch.Row("2026-10-02T22:15:00", 2000L, "ai", "我陪着你呢，先把纸巾拿好", "recent"),
            CommMemorySearch.Row("2026-10-03T20:00:00", 3000L, "me", "肖邦那首降E大调夜曲的左手伴奏总是弹不稳", "recent"),
            CommMemorySearch.Row("2026-10-04T09:00:00", 4000L, "me", "今天去超市买了苹果和牛奶", "recent"),
        )
        val synRes = CommMemorySearch.search(rows, query = "心态崩 难过", limit = 5)
        assertTrue(synRes.getBoolean("ok"))
        assertTrue(synRes.getString("mode").startsWith("hybrid_rrf"))
        assertTrue(synRes.getInt("matched") >= 1)
        assertTrue("委屈" in synRes.getJSONArray("results").getJSONObject(0).getString("text"))

        val ngRes = CommMemorySearch.search(rows, query = "肖邦夜曲钢琴伴奏", limit = 5)
        assertTrue(ngRes.getBoolean("ok"))
        assertTrue(ngRes.getInt("matched") >= 1)
        assertTrue("肖邦" in ngRes.getJSONArray("results").getJSONObject(0).getString("text"))

        // 会话分块跨句召回 + 多路 queries + 话题索引卡加权
        val chunkRows = listOf(
            CommMemorySearch.Row("2026-10-10T21:00:00", 1_000_000L, "me", "今天的物理模考完全考砸了", "recent"),
            CommMemorySearch.Row("2026-10-10T21:01:00", 1_060_000L, "ai", "别委屈了，先把错题放一边休息会儿", "recent"),
            CommMemorySearch.Row("2026-10-12T10:00:00", 9_000_000L, "me", "午饭想吃番茄炒蛋", "recent"),
        )
        val cards = listOf(
            CommMemorySearch.TopicCard("2026-10-10", listOf("受挫", "安慰"), "考后情绪低落得到暖心陪伴")
        )
        val chunkRes = CommMemorySearch.search(
            chunkRows,
            query = "物理模考 委屈",
            queries = listOf("受挫 暖心陪伴"),
            limit = 5,
            topicCards = cards,
        )
        assertTrue(chunkRes.getBoolean("ok"))
        assertTrue(chunkRes.has("topic_cards"))
        assertTrue(chunkRes.getJSONArray("results").getJSONObject(0).getString("at").startsWith("2026-10-10"))
    }

    @Test
    fun phoneHandsOffUserMessageToOnlinePcAndFallsBackWhenOffline() {
        val dir = Files.createTempDirectory("oit_pc_handoff_").toFile()
        val pDir = File(dir, "personas").apply { mkdirs() }
        try {
            val now = java.time.LocalDateTime.of(2026, 11, 27, 12, 30, 0)
            var localCalls = 0
            var syncCalls = 0
            var pcUp = true
            val c = Comm(dir, pDir, { now }) { _, _, _ ->
                localCalls += 1
                "手机兜底回复"
            }
            File(pDir, "Claudia_templates.json").delete()
            c.reloadSchedule()
            c.pcOnline = { pcUp }
            c.leader = { !pcUp }
            c.onSync = { syncCalls += 1 }

            // PC 在线且手机未配 API Key：允许发送、立即同步给 PC、不触发手机本地请求
            val err = c.send("手机发给PC处理的消息")
            assertTrue("PC 在线转交不应被本机 API 校验拦住: $err", err.isEmpty())
            assertTrue("应立即触发同步推送给 PC", syncCalls >= 1)
            assertTrue("PC 在线时不应由手机本地调用 AI", localCalls == 0)

            // 给手机配好本地测试 Profile，模拟 PC 突然掉线后 tick 触发手机兜底
            AiConfig(File(dir, "ai_config.json")).also {
                it.provider = "custom"
                it.profiles["custom"] = Profile("custom", "http://localhost:1/v1", "openai", "m", "")
                it.save()
            }
            pcUp = false
            c.tick()
            val deadline = System.currentTimeMillis() + 5_000L
            while (c.busy && System.currentTimeMillis() < deadline) Thread.sleep(30L)
            assertTrue("PC 掉线后手机应自动兜底处理未回复消息", localCalls >= 1)
        } finally {
            dir.deleteRecursively()
        }
    }
}
