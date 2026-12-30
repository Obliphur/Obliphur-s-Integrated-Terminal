package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.LocalDateTime

class StabilityRegressionTest {

    @Test
    fun parseSlotRejectsOverflowWithoutThrowing() {
        assertNull(parseSlot("9999999999"))
        assertNull(parseSlot("9999999999:00"))
        assertNull(parseSlot("12:9999999999"))
        assertNull(parseSlot("12345678901234"))
        assertEquals(23 * 60 + 30, parseSlot("23:30"))
    }

    @Test
    fun voiceInitAndProfilesIgnoreMalformedEntries() {
        val dir = Files.createTempDirectory("oit-voice-test").toFile()
        try {
            val bad = JSONObject()
                .put("ts", 1L)
                .put("enabled", false)
                .put("profiles", JSONArray()
                    .put(JSONObject.NULL)
                    .put("not-an-object")
                    .put(JSONObject().put("id", "p1").put("name", "Test").put("api_key", "")))
            File(dir, "ai_voice.json").writeText(bad.toString())
            val voice = Voice(dir)
            val profiles = voice.profiles()
            assertTrue(profiles.any { it.optString("id") == "p1" })
            assertTrue(profiles.any { it.optString("id") == Voice.CLAUDIA })
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun storeWriteDiscardAndAppendWorkSafely() {
        val dir = Files.createTempDirectory("oit-store-test").toFile()
        try {
            val json = File(dir, "state.json")
            val log = File(dir, "test.log")
            assertTrue(Store.write(json, JSONObject().put("ok", true)))
            assertEquals(true, Store.readObj(json)?.optBoolean("ok"))
            Store.discardPending(500)
            Store.append(log, "entry-1")
            assertTrue(log.readText().contains("entry-1"))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun dataStoreGuardsOutOfRangeHalfIndex() {
        val dir = Files.createTempDirectory("oit-ds-test").toFile()
        try {
            val dm = DataStore(dir, { 3600.0 }, { "auto" })
            assertEquals("", dm.halfText("2026-01-01", 9, -1))
            assertEquals("", dm.halfText("2026-01-01", 9, 2))
            assertEquals("", dm.unitText("2026-01-01/9/0"))
            assertEquals("", dm.unitText("2026-01-01/9/3"))
            dm.setHalfText("2026-01-01", 9, -1, "bad")
            dm.setHalfText("2026-01-01", 9, 5, "bad")
            assertEquals("", dm.hourText("2026-01-01", 9))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun routineStoreSkipsCorruptTimestamps() {
        val dir = Files.createTempDirectory("oit-rt-test").toFile()
        try {
            val f = File(dir, "rt.json")
            val spec = RoutineSpec()
            val rs = RoutineStore(f, spec, "seed1")
            rs.upto = LocalDateTime.of(2026, 12, 30, 12, 0)
            rs.tl.add(arrayOf("focus", "not-a-date", "2026-12-30T11:00:00", "study"))
            rs.tl.add(arrayOf("focus", "2026-12-30T10:00:00", "2026-12-30T11:00:00", "study"))
            rs.cells["2026-12-30Tbad"] = 60 to "bad"
            rs.cells["2026-12-30T10:00"] = 60 to "study"
            val segs = rs.segments(LocalDateTime.of(2026, 12, 30, 9, 0), LocalDateTime.of(2026, 12, 30, 12, 0))
            assertEquals(1, segs.size)
            val lines = rs.logLines(LocalDateTime.of(2026, 12, 30, 12, 0))
            assertEquals(listOf("10:00 study"), lines)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun commClearResetsBusyAndIgnoresStaleRelationshipEpoch() {
        val dir = Files.createTempDirectory("oit-comm-busy").toFile()
        try {
            val personas = File(dir, "personas").apply { mkdirs() }
            val comm = Comm(dir, personas)
            val busyField = Comm::class.java.getDeclaredField("busy").apply { isAccessible = true }
            val epochField = Comm::class.java.getDeclaredField("epoch").apply { isAccessible = true }
            val relFinish = Comm::class.java.declaredMethods.first { it.name == "relationshipFinish" }.apply { isAccessible = true }
            val relClass = relFinish.parameterTypes[0]
            val relCtor = relClass.declaredConstructors.first().apply { isAccessible = true }

            // 模拟关系判定在途时 clear()，迟到的旧 epoch 回调仍必须释放 busy 而不死锁
            busyField.setBoolean(comm, true)
            val staleEpoch = epochField.getInt(comm)
            comm.clear()
            val staleResult = relCtor.newInstance(staleEpoch, "user", System.currentTimeMillis(), null)
            assertNotNull(staleResult)
            relFinish.invoke(comm, staleResult)
            assertFalse(busyField.getBoolean(comm))
        } finally {
            commStopQuietly(dir)
        }
    }

    private fun commStopQuietly(dir: File) {
        runCatching { dir.deleteRecursively() }
    }
}
