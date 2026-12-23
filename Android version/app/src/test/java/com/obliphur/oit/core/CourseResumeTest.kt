package com.obliphur.oit.core

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.nio.file.Files

class CourseResumeTest {
    @Test fun sixSubjectsResumeOriginalQuestionWithoutSubmitting() {
        val dir = Files.createTempDirectory("oit_resume").toFile()
        try {
            val store = CourseProgressStore(dir)
            for (id in listOf("oep", "physics", "chinese", "chemistry", "biology", "gaokao_english")) {
                val topic = CourseCatalog.curriculum(id)!!.topics.first()
                fun open() = CoursePractice(dir, CourseCatalog.course(id)!!, "study", topic, "practice")
                val p = open()
                val first = p.start(listOf("原题一", "原题二"), "基础")
                p.answer(first, "已答", CourseMark(98.0, "正确"))
                val second = open().resume(store.resume(id)!!)
                open().saveDraft(second, "  推导\n未完成")
                val point = CourseProgressStore(dir).resume(id)!!
                assertEquals(2, point.number)
                assertEquals(first.getString("id") + ":1", point.id)
                val batch = open().resume(point)
                val row = batch.getJSONArray("questions").getJSONObject(1)
                assertEquals("原题二", row.getString("stem"))
                assertEquals("  推导\n未完成", row.getString("draft"))
                assertFalse(row.has("score") || row.has("answer") || batch.has("result"))
                assertTrue(store.assessments(id).isEmpty() && store.mistakes(id).isEmpty())
                assertTrue(open().discard(batch))
                assertNull(store.resume(id))
            }
        } finally { dir.deleteRecursively() }
    }

    @Test fun remoteQuestionIsIsolatedAndTombstoneWinsOverStaleDraft() {
        val dir = Files.createTempDirectory("oit_sync_resume").toFile()
        try {
            val store = CourseProgressStore(dir)
            val topic = CourseCatalog.curriculum("physics")!!.topics.first { it.id == "P03" }
            fun open() = CoursePractice(dir, CourseCatalog.course("physics")!!, "study", topic, "practice")
            val local = open().start(listOf("本机题目"), "基础")
            val ts = store.resume("physics")!!.ts + 5
            val remote = CourseResume(ts, "practice", "P03", id = "win", stem = "远端题目", draft = "草稿", number = 7)
            val doc = mapOf("gaokao:physics" to JSONObject().put("resume", remote.json()))
            assertTrue(store.applySyncDoc(doc))
            val p = open()
            val single = p.resume(store.resume("physics")!!)
            assertEquals(7, single.getInt("number"))
            assertEquals("草稿", single.getJSONArray("questions").getJSONObject(0).getString("draft"))
            p.answer(single, "作答", CourseMark(90.0, "通过"))
            store.applySyncDoc(doc)
            assertNull(store.resume("physics"))
            val tombstone = (store.syncDoc()["gaokao:physics"] as JSONObject).getJSONObject("resume")
            assertTrue(tombstone.length() == 1 && tombstone.getLong("ts") > ts)
            assertEquals(local.getString("id"), open().load()!!.getString("id"))
        } finally { dir.deleteRecursively() }
    }

    @Test fun questionImageRefsSurviveCrossDeviceResume() {
        val dir = Files.createTempDirectory("oit_resume_qimg").toFile()
        try {
            val store = CourseProgressStore(dir)
            val topic = CourseCatalog.curriculum("chemistry")!!.topics.first()
            val sha = "b".repeat(64)
            val remote = CourseResume(System.currentTimeMillis(), "practice", topic.id, id = "remote_q",
                stem = "看图作答", draft = "", number = 3,
                questionImageRefs = listOf(JSONObject().put("sha256", sha).put("role", "question").put("caption", "装置图")))
            val doc = mapOf("gaokao:chemistry" to JSONObject().put("resume", remote.json()))
            assertTrue(store.applySyncDoc(doc))
            val saved = store.resume("chemistry")!!
            assertEquals(1, saved.questionImageRefs.size)
            assertEquals(sha, saved.questionImageRefs[0].getString("sha256"))

            val practice = CoursePractice(dir, CourseCatalog.course("chemistry")!!, "study", topic, "practice")
            val batch = practice.resume(saved)
            val row = batch.getJSONArray("questions").getJSONObject(0)
            assertEquals(sha, row.getJSONArray("question_image_refs").getJSONObject(0).getString("sha256"))
            practice.update(batch) { _, item -> item.put("draft", "未完成") }
            assertEquals(sha, store.resume("chemistry")!!.questionImageRefs[0].getString("sha256"))
        } finally { dir.deleteRecursively() }
    }

    @Test fun masteryDraftFollowsHintRevisionAndSyncsWithoutGrading() {
        val dir = Files.createTempDirectory("oit_check_resume").toFile()
        try {
            val store = CourseProgressStore(dir)
            val peer = CourseProgressStore(File(dir, "peer"))
            val id = "chemistry"
            val topic = CourseCatalog.curriculum(id)!!.topics.first()
            fun lesson() = store.gaokaoTrack(id, topic).lessons.first()
            val before = lesson()
            val legacyInFlight = JSONObject(before.mastery.toString()).put(
                "active",
                JSONObject()
                    .put("mode", "practice")
                    .put("stem", "原题")
                    .put("hints", org.json.JSONArray())
                    .put("session", java.util.UUID.randomUUID().toString())
                    .put("started", System.currentTimeMillis())
                    .put("wait_ms", 0L),
            )
            assertTrue(store.saveMastery(id, before, legacyInFlight))
            val active = lesson()
            assertTrue(store.saveCheckDraft(id, active, "一半"))
            assertTrue(store.saveMastery(id, active, CourseMastery.hint(active.mastery, """{"hint":"想想"}""")))
            assertFalse(store.saveCheckDraft(id, active, "旧回包"))
            assertTrue(peer.applySyncDoc(store.syncDoc()))
            val saved = peer.resume(id)!!
            assertEquals("一半", saved.draft)
            assertTrue(saved.matches(peer.gaokaoTrack(id, topic).lessons.first()))
            assertFalse(lesson().mastery.has("history"))
            assertTrue(store.saveMastery(id, lesson(), JSONObject()))
            assertTrue(peer.applySyncDoc(store.syncDoc()))
            assertNull(peer.resume(id))
        } finally { dir.deleteRecursively() }
    }
}
