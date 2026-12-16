package com.obliphur.oit.core

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneId

class CommBookTest {
    private val today = "2026-12-16"
    private val now = LocalDate.parse(today).atStartOfDay(ZoneId.systemDefault()).toInstant().toEpochMilli()
    private val book = JSONObject()
    private fun records() = CommBook.rows(book)
    private fun edit(id: String, action: String, text: String = "", due: String = "") =
        CommBook.update(book, id, action, text, due, now)
    private fun ingest(item: String) = CommBook.ingest(book, """{"mem_auto":"- 测试摘要","memories":[$item]}""",
        mapOf("M" to "me", "A" to "ai", "X" to "me", "Y" to "ai"), now)

    @Test fun migrationKeepsOrderAndDesktopIdentifiers() {
        val auto = "- 用户在准备考试\n- 喜欢钢琴"
        val live = "- [#E1] 巴赫"
        CommBook.importLegacy(book, auto, live, now)
        assertEquals(auto to live, CommBook.project(book, today))
        assertEquals("ac529ded6c9a105cc5b1c0ba", records().single { it.getString("kind") == "live" }.getString("id"))
        CommBook.importLegacy(book, auto, live, now + 100)
        assertTrue(records().all { it.getLong("ts") == now })
        assertEquals(auto, CommBook.ingest(book, auto, emptyMap(), now))
        assertEquals("", CommBook.ingest(book, """{"mem_auto":"损坏""", emptyMap(), now))
    }

    @Test fun concurrentAdditionsWithSameSlotConverge() {
        val second = JSONObject()
        CommBook.importLegacy(book, "", "- [#E1] 巴赫", now)
        CommBook.importLegacy(second, "", "- [#E1] 肖邦", now)
        assertTrue(CommBook.merge(book, second))
        assertTrue(CommBook.merge(second, book))
        val live = CommBook.project(book, today).second
        assertEquals(live, CommBook.project(second, today).second)
        assertTrue("[#E2]" in live && "巴赫" in live && "肖邦" in live)
        assertFalse(CommBook.merge(book, second))
        CommBook.importLegacy(book, "", live.replace("肖邦", "肖邦夜曲"), now + 1)
        assertTrue(records().single { it.getString("text") == "肖邦夜曲" }.getString("supersedes").isNotBlank())
    }

    @Test fun tombstoneOutranksEditAndRejectsOldGeneration() {
        assertTrue(edit("", "add", "旧计划"))
        val copy = JSONObject(book.toString())
        val id = records().single().getString("id")
        assertTrue(CommBook.update(copy, id, "pin", "", "", now + 1))
        assertTrue(edit(id, "delete"))
        assertFalse(CommBook.merge(book, copy))
        assertTrue(CommBook.merge(copy, book))
        assertTrue(CommBook.rows(copy).isEmpty())
        assertFalse(copy.toString().contains("旧计划"))
        assertFalse(CommBook.merge(JSONObject().put("clear", now + 30), copy.put("clear", now)))
    }

    @Test fun verifiedSourcesAndReinforcement() {
        assertEquals("- 测试摘要", ingest("""{"kind":"fact","source":"user","text":"喜欢钢琴","uids":["A"]}"""))
        ingest("""{"kind":"commitment","source":"user","text":"给你寄信","uids":["M"]}""")
        ingest("""{"kind":"boundary","source":"inferred","text":"不喝咖啡","uids":["M"]}""")
        ingest("""{"kind":"episode","source":"ai","text":"看雪","uids":["伪造"]}""")
        assertTrue(records().isEmpty())
        val msg = """{"kind":"fact","source":"user","text":"喜欢钢琴","uids":["M"]}"""
        ingest(msg)
        ingest(msg)
        assertEquals("82a37dcf4b1fa2e9633495df", records().single().getString("id"))
        assertEquals(1, records().single().getInt("count"))
        ingest(msg.replace("M", "X"))
        assertEquals(2, records().single().getInt("count"))
        assertTrue(edit(records().single().getString("id"), "mute"))
        assertEquals(setOf("M", "X"), CommBook.blocked(book))
        assertFalse("钢琴" in CommBook.context(book))
    }

    @Test fun correctedFactsKeepTimelineAndStopRecall() {
        ingest("""{"kind":"preference","source":"user","text":"喜欢喝咖啡","uids":["M"]}""")
        val id = records().single().getString("id")
        assertTrue(edit(id, "correct", "下午不喝咖啡"))
        assertEquals("superseded", records().single { it.getString("id") == id }.getString("status"))
        assertEquals("下午不喝咖啡", records().single { it.getString("supersedes") == id }.getString("text"))
        assertTrue("M" in CommBook.blocked(book))
        val note = CommBook.recall(book, "要咖啡吗", today, now)
        assertTrue("下午不喝咖啡" in note && "喜欢喝咖啡" !in note)
        assertEquals("", CommBook.recall(book, "要咖啡吗", today, now + 10))
    }

    @Test fun commitmentsAndWaitingForResults() {
        ingest("""{"kind":"commitment","source":"ai","text":"考完寄信","scope":"考试结束","uids":["A"]}""")
        assertTrue("考完寄信" in CommBook.recall(book, "考试结束了", today, now))
        val id = records().single().getString("id")
        val asked = """{"target":"$id","status":"asked","source":"ai","uids":["Y"]}"""
        ingest(asked)
        ingest(asked)
        assertEquals(1, records().single().getInt("asked"))
        ingest("""{"target":"$id","status":"waiting","source":"user","uids":["M"]}""")
        assertEquals("2026-12-19", records().single().getString("due"))
        assertTrue(edit(id, "defer", due = "2026-12-24"))
        assertEquals("", CommBook.recall(book, "考试结束了", today, now))
        assertTrue("考完寄信" in CommBook.recall(book, "", "2026-12-24", now + 8 * 86400000L))
        assertTrue(edit(id, "done"))
        assertEquals("", CommBook.recall(book, "考试结束了", "2026-12-25", now + 9 * 86400000L))
    }

    @Test fun summaryCannotRestoreMutedOrDeletedItem() {
        val summary = "- 喜欢钢琴"
        CommBook.importLegacy(book, summary, "", now)
        ingest("""{"kind":"fact","source":"user","text":"喜欢钢琴","uids":["M"]}""")
        val key = records().single { it.optString("lane") == "book" }.getString("id")
        assertTrue(edit(key, "mute"))
        CommBook.importLegacy(book, summary, "", now + 2)
        assertEquals("", CommBook.project(book, today).first)
        assertFalse("钢琴" in CommBook.context(book))
        assertTrue(edit(key, "delete"))
        CommBook.importLegacy(book, summary, "", now + 3)
        ingest("""{"kind":"preference","source":"user","text":"喜欢钢琴","uids":["X"]}""")
        assertEquals("", CommBook.project(book, today).first)
        assertEquals("", CommBook.recall(book, "钢琴", today, now + 4))
    }

    @Test fun oldToolRemovalMeansAskedAndExpiryIsInclusive() {
        CommBook.importLegacy(book, "", "- [#E1] [回访:2026-12-16] 考试成绩", now)
        CommBook.importLegacy(book, "", "", now + 1)
        assertEquals("asked", records().single().getString("status"))
        assertEquals("", CommBook.project(book, today).second)
        ingest("""{"kind":"experience","text":"练琴时先讲指法","source":"inferred","until":"2026-12-16","uids":["M"]}""")
        assertTrue("推测" in CommBook.recall(book, "练琴", today, now))
        assertEquals("", CommBook.recall(book, "练琴", "2026-12-17", now + 86400000L))
    }
}
