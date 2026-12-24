package com.obliphur.oit.core

import com.obliphur.oit.ai.AiConfig
import com.obliphur.oit.ai.Profile
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.LocalDateTime

/** 人设目录快照: 缓存不能把新建 / 删除的人设藏起来. */
class CommPersonaDirTest {
    private fun comm(td: File): Comm {
        val dir = File(td, "d").apply { mkdirs() }
        AiConfig(File(dir, "ai_config.json")).also {
            it.provider = "custom"
            it.profiles["custom"] = Profile("custom", "http://localhost:1/v1", "openai", "m", "")
            it.save()
        }
        return Comm(dir, File(td, "p"), { LocalDateTime.of(2026, 11, 2, 9, 0) }) { _, _, _ -> "" }
    }

    @Test
    fun newAndDeletedPersonaFilesAreVisibleImmediately() {
        val td = Files.createTempDirectory("oit_personadir").toFile()
        val c = comm(td)
        try {
            assertFalse("TestOnly.txt" in c.listPersonas())          // 先填上快照
            assertTrue("Gemina.txt" in c.listPersonas())
            File(c.personas, "TestOnly.txt").writeText("你是 TestOnly.", Charsets.UTF_8)
            assertTrue("新建的人设马上能看到", "TestOnly.txt" in c.listPersonas())
            File(c.personas, "TestOnly.txt").delete()
            assertFalse("删掉的人设马上消失", "TestOnly.txt" in c.listPersonas())
        } finally {
            c.flush(); c.voice.close(); td.deleteRecursively()
        }
    }

    @Test
    fun companionFilesAndPerTickSnapshotStayConsistent() {
        val td = Files.createTempDirectory("oit_personadir2").toFile()
        val c = comm(td)
        try {
            c.tick()                                                  // tick 里冻结一次目录快照
            File(c.personas, "TestOnly.txt").writeText("你是 TestOnly.", Charsets.UTF_8)
            File(c.personas, "TestOnly_schedule.txt").writeText("13:00-14:00:空闲", Charsets.UTF_8)
            assertTrue("tick 之后新建的文件马上能看到", "TestOnly.txt" in c.listPersonas())
            assertTrue("配套文件要列出来", "TestOnly_schedule.txt" in c.companionFiles())
            assertEquals("TestOnly.txt", c.baseOfCompanion("TestOnly_schedule.txt"))
            assertFalse("配套文件不算人设", "TestOnly_schedule.txt" in c.listPersonas())
            File(c.personas, "TestOnly_schedule.txt").delete()
            File(c.personas, "TestOnly.txt").delete()
            assertFalse("TestOnly_schedule.txt" in c.companionFiles())
            assertFalse("TestOnly.txt" in c.listPersonas())
        } finally {
            c.flush(); c.voice.close(); td.deleteRecursively()
        }
    }
}
