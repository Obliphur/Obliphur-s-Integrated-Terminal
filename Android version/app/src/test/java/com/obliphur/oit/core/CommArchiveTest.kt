package com.obliphur.oit.core

import com.obliphur.oit.core.CommMemorySearch.Row
import com.obliphur.oit.core.CommMemorySearch.TopicCard
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class CommArchiveTest {
    @get:Rule val tmp = TemporaryFolder()
    private val day = "2026-10-10"
    private val pid = "case"
    private val rows = listOf(
        Row(day, 100L, "me", "今天吃炒饭", uid = "a"),
        Row(day, 200L, "me", "外面下雨了", uid = "b"),
        Row(day, 300L, "me", "钢琴刚调完音", uid = "c"),
    )

    @Test fun topicRequiresProvenance() {
        val card = TopicCard(day, listOf("天文"), "约好观测土星环")
        val onlyCard = CommMemorySearch.search(rows, "土星环", topicCards = listOf(card))
        assertEquals(0, onlyCard.getInt("matched"))
        assertEquals("summary", onlyCard.getJSONArray("topic_cards").getJSONObject(0).getString("source"))
        val specific = CommMemorySearch.search(rows, "土星环", topicCards = listOf(card.copy(sourceUids = listOf("b"))))
        assertEquals(1, specific.getInt("matched"))
        assertEquals("b", specific.getJSONArray("results").getJSONObject(0).getString("uid"))
    }

    @Test fun incrementalArchiveAndClearBarrier() {
        val dir = tmp.root
        val log = File(dir, "chat_archive/case.jsonl")
        log.parentFile!!.mkdirs()
        log.writeText("坏行\r\n" + """{"role":"ai","text":"冬天去北海道看雪❄","uid":"snow","ts":88}""")
        assertEquals(3, CommMemorySearch.append(dir, pid, rows + rows))
        assertEquals(0, CommMemorySearch.append(dir, pid, rows))
        assertEquals("b", CommMemorySearch.quickRecall(dir, pid, "今天下雨了").single().uid)
        assertEquals("snow", CommMemorySearch.quickRecall(dir, pid, "还记得北海道吗").single().uid)
        assertTrue(CommMemorySearch.quickRecall(dir, pid, "你还记得吗").isEmpty())
        assertTrue(CommMemorySearch.quickRecall(dir, pid, "北海道", setOf("snow")).isEmpty())
        assertEquals("钢琴刚调完音", CommMemorySearch.evidence(dir, pid, setOf("c")).single().text)
        assertEquals(1, CommMemorySearch.append(dir, pid, listOf(Row(day, 400, "ai", "想去看土星环", uid = "d"))))
        assertEquals("d", CommMemorySearch.quickRecall(dir, pid, "土星环").single().uid)
        assertEquals(5, CommMemorySearch.loadArchive(dir, pid).first.size)
        val cards = File(dir, "archive_index_case.jsonl")
        cards.writeText("""{"date":"2026-10-10","topic":"雪景","source_uids":["snow"]}""")
        assertEquals(listOf("snow"), CommMemorySearch.loadArchive(dir, pid).second.single().sourceUids)
        val oldBytes = log.readBytes()
        CommMemorySearch.clear(dir, pid, 200L)
        CommMemorySearch.clear(dir, pid, 100L)
        assertEquals(listOf("c", "d"), CommMemorySearch.loadArchive(dir, pid).first.map { it.uid })
        assertEquals(0, CommMemorySearch.append(dir, pid, rows))
        log.writeBytes(oldBytes)
        cards.writeText("""{"topic":"雪景"}""")
        assertTrue(CommMemorySearch.loadArchive(dir, pid).second.isEmpty())
        assertTrue(CommMemorySearch.quickRecall(dir, pid, "北海道").isEmpty())
        assertTrue(CommMemorySearch.evidence(dir, pid, setOf("b", "snow")).isEmpty())
        assertEquals(listOf("c", "d"), CommMemorySearch.loadArchive(dir, pid).first.map { it.uid })
        CommMemorySearch.clear(dir, pid, 400L)
        assertTrue(!log.exists())
    }
}
