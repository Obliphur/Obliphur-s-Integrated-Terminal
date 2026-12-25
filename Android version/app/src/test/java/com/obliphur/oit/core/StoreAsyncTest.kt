package com.obliphur.oit.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/** Store 的后台写盘: 写了马上能读到, 合并到最后一份, 落盘后文件是正确的. */
class StoreAsyncTest {
    private fun tmp(): File = Files.createTempDirectory("oit-store-async").toFile()

    @Test
    fun writeIsReadableBeforeFlushAndLandsOnDisk() {
        val dir = tmp()
        Store.setAsyncWritesForTest(true)
        try {
            val f = File(dir, "a.json")
            for (i in 1..200) {
                assertTrue(Store.write(f, JSONObject().put("v", i)))
                // 不等后台: 刚写完的这一次读取必须已经是新值 (读的是还没落盘的快照).
                assertEquals(i, Store.readObj(f)!!.getInt("v"))
            }
            assertTrue(Store.flush(5_000))
            assertEquals(200, JSONObject(f.readText(Charsets.UTF_8)).getInt("v"))
            assertEquals(0L, Store.failedWrites())
        } finally {
            Store.setAsyncWritesForTest(false)
            dir.deleteRecursively()
        }
    }

    @Test
    fun cachedReadSeesPendingSnapshotAndInvalidatesOnNextWrite() {
        val dir = tmp()
        Store.setAsyncWritesForTest(true)
        try {
            val f = File(dir, "cache.json")
            assertTrue(Store.write(f, JSONObject().put("v", 1)))
            assertEquals(1, Store.readObjCached(f)!!.getInt("v"))
            // 同一份快照在落盘前复用缓存.
            assertEquals(1, Store.readObjCached(f)!!.getInt("v"))
            assertTrue(Store.write(f, JSONObject().put("v", 2)))
            assertEquals(2, Store.readObjCached(f)!!.getInt("v"))
            assertTrue(Store.flush(5_000))
            assertEquals(2, Store.readObjCached(f)!!.getInt("v"))
            assertTrue(Store.write(f, JSONObject().put("v", 3)))
            assertEquals(3, Store.readObjCached(f)!!.getInt("v"))
            assertTrue(Store.flush(5_000))
            assertEquals(3, JSONObject(f.readText(Charsets.UTF_8)).getInt("v"))
        } finally {
            Store.setAsyncWritesForTest(false)
            dir.deleteRecursively()
        }
    }

    @Test
    fun failedAttemptKeepsEarlierDiskStateAndRetriesWithoutBlockingOtherFiles() {
        val dir = tmp()
        Store.setAsyncWritesForTest(true)
        try {
            val store = CourseProgressStore(dir)
            val f = File(dir, "course/course_state.json")
            assertNull(store.saveStage0AttemptResult("music", "q", "first"))
            val prior = f.readText()
            // 制造不能写入临时文件的故障，不依赖测试机文件权限。
            val obstacle = File(f.path + ".tmp")
            assertTrue(obstacle.mkdir())
            assertEquals("save_failed", store.saveStage0AttemptResult("music", "q", "second"))
            assertTrue(Store.failedWrites() > 0L)
            assertEquals(prior, f.readText())
            assertEquals("second", store.stage0Attempts("music").getJSONObject("q").getString("answer"))
            val other = File(dir, "other.json")
            assertTrue(Store.submit(other, JSONObject())!!.await())
            assertFalse(Store.flush())
            assertTrue(other.isFile)
            assertTrue(obstacle.delete())
            assertTrue(Store.flush())
            val saved = JSONObject(f.readText()).getJSONObject("stage0_trials").getJSONObject("music").getJSONObject("q")
            assertEquals("second", saved.getString("answer"))
        } finally {
            Store.setAsyncWritesForTest(false)
            dir.deleteRecursively()
        }
    }

    @Test
    fun discardPracticeCancelsFailedQueuedDraftEvenBeforeFirstWrite() {
        val dir = tmp()
        Store.setAsyncWritesForTest(true)
        try {
            val topic = CourseCatalog.curriculum("oep")!!.topics.first()
            val practice = CoursePractice(dir, CourseCatalog.course("oep")!!, "study", topic, "practice")
            val f = practice.queuePath
            val obstacle = File(f.path + ".tmp")
            assertTrue(obstacle.mkdirs())
            val first = practice.start(listOf("一", "二"), "基础")
            val draft = practice.saveDraft(first, "未完成")
            assertFalse(Store.flush())
            assertFalse(f.exists())
            assertNotNull(Store.readObjCached(f))
            assertTrue(practice.discard(draft))
            assertTrue(obstacle.delete())
            assertTrue(Store.flush())
            assertNull(practice.load())
            assertNull(Store.readObjCached(f))
            assertFalse(f.exists())
            // 已落盘后自动保存并立刻删除，任何较早的写入都不能复活练习。
            val second = practice.start(listOf("三", "四"), "基础")
            assertTrue(Store.flush())
            assertTrue(f.exists())
            assertTrue(practice.discard(practice.saveDraft(second, "新草稿")))
            assertTrue(Store.flush())
            assertNull(practice.load())
            assertFalse(f.exists())
        } finally {
            Store.setAsyncWritesForTest(false)
            dir.deleteRecursively()
        }
    }

    @Test
    fun resetCancelsRetryAndInvalidatesCachedSnapshot() {
        val dir = tmp()
        Store.setAsyncWritesForTest(true)
        try {
            val f = File(dir, "a.json")
            val obstacle = File(f.path + ".tmp")
            assertTrue(obstacle.mkdir())
            assertFalse(Store.submit(f, JSONObject().put("old", true))!!.await())
            assertNotNull(Store.readObjCached(f))
            Store.discardPending()
            assertTrue(obstacle.delete())
            assertTrue(Store.flush())
            assertNull(Store.readObjCached(f))
            assertFalse(f.exists())
        } finally {
            Store.setAsyncWritesForTest(false)
            dir.deleteRecursively()
        }
    }

    @Test
    fun concurrentWritersKeepTheLastWholeSnapshot() {
        val dir = tmp()
        Store.setAsyncWritesForTest(true)
        try {
            val f = File(dir, "concurrent.json")
            val threads = 4
            val rounds = 60
            val start = CountDownLatch(1)
            val error = AtomicReference<Throwable?>()
            val workers = (0 until threads).map { t ->
                Thread {
                    try {
                        start.await(5, TimeUnit.SECONDS)
                        for (i in 0 until rounds) {
                            Store.write(f, JSONObject().put("t", t).put("i", i)
                                .put("pad", "x".repeat(500)))
                            // 读写同时进行, 读到的每一份都必须是完整 JSONObject.
                            assertNotNull(Store.readObj(f))
                        }
                    } catch (e: Throwable) {
                        error.set(e)
                    }
                }.apply { isDaemon = true; start() }
            }
            start.countDown()
            for (w in workers) w.join(10_000)
            error.get()?.let { throw it }
            assertTrue(Store.flush(5_000))
            val last = JSONObject(f.readText(Charsets.UTF_8))
            assertTrue(last.has("t") && last.has("i"))
            assertEquals(0, last.optJSONObject("broken")?.length() ?: 0)
            assertEquals(0L, Store.failedWrites())
        } finally {
            Store.setAsyncWritesForTest(false)
            dir.deleteRecursively()
        }
    }
}
