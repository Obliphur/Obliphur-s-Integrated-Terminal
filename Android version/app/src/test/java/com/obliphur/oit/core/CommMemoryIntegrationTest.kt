package com.obliphur.oit.core

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.LocalDateTime

class CommMemoryIntegrationTest {
    @Test fun offlineMergeReloadLegacyAndClear() {
        val tmp = Files.createTempDirectory("oit_memory_integration").toFile()
        try {
            val clock = LocalDateTime.of(2026, 11, 27, 15, 0)
            fun open(device: String) = Comm(File(tmp, device).also { it.mkdirs() }, File(tmp, "personas"), { clock }) { _, _, _ -> error("离线") }
                .also { it.set(persona = "Claudia.txt") }
            val a = open("A")
            val b = open("B")
            val p = a.pid
            assertTrue(p.isNotEmpty())
            assertEquals(p, b.pid)
            a.applyDoc(mapOf("mem:$p" to JSONObject().put("a", "- 喜欢钢琴").put("e", "- [#E1] 练琴").put("t", 1000L)))
            assertEquals(2, a.memoryRows().size)
            assertTrue(a.memoryUpdate(p, "", "add", "周末练巴赫"))
            assertTrue(b.memoryUpdate(p, "", "add", "排练改期", "2026-12-02"))
            val docA = a.syncDoc()
            val docB = b.syncDoc()
            a.applyDoc(docB); b.applyDoc(docA)
            assertEquals(4, a.memoryRows().size)
            assertEquals(a.memoryRows().map { it.getString("id") }.toSet(), b.memoryRows().map { it.getString("id") }.toSet())
            a.flush(); b.flush()
            val restored = open("B")
            assertEquals(4, restored.memoryRows().size)
            val id = restored.memoryRows().first { "巴赫" in it.optString("text") }.getString("id")
            assertTrue(restored.memoryUpdate(p, id, "delete"))
            a.applyDoc(restored.syncDoc()); a.applyDoc(docA)
            assertFalse(a.memoryRows().any { "巴赫" in it.optString("text") })
            CommMemorySearch.append(restored.dir, p, listOf(CommMemorySearch.Row("2026-10-10", 1001L, "me", "北海道", uid = "cold")))
            assertEquals(1, CommMemorySearch.evidence(restored.dir, p, setOf("cold")).size)
            a.clear()
            restored.applyDoc(a.syncDoc())
            restored.applyDoc(docA)
            assertTrue(restored.memoryRows().isEmpty())
            assertTrue(restored.memLive.isEmpty() && restored.memAuto.isEmpty())
            assertTrue(CommMemorySearch.evidence(restored.dir, p, setOf("cold")).isEmpty())
            restored.flush(); a.flush()
            val after = open("B")
            assertTrue(after.memoryRows().isEmpty())
            after.flush()
        } finally { tmp.deleteRecursively() }
    }
}
