package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.LocalDate

class CourseTest {
    private fun tmpDir(): File = Files.createTempDirectory("oit_course_test").toFile()

    @Test
    fun catalogIncludesAllDesktopCurricula() {
        val courses = CourseCatalog.courses()
        assertEquals(9, courses.size)
        assertEquals(20, CourseCatalog.curriculum("music")?.topics?.size)
        assertEquals(18, CourseCatalog.curriculum("oep")?.topics?.size)
        assertTrue(CourseCatalog.curriculum("physics")?.topics?.any { it.mustMemorize.isNotEmpty() } == true)
    }

    @Test
    fun recentQuestionsFollowModuleAndGenerationOrder() {
        val dir = tmpDir()
        try {
            val store = CourseProgressStore(dir)
            val rows = JSONArray()
            for (i in 1..32) rows.put(JSONObject().put("stem", "Q$i").put("answer", "private"))
            val math = JSONObject().put("recent_questions", JSONObject().put("M01", rows))
            val root = JSONObject().put("courses", JSONObject().put("oep", math))
            assertTrue(Store.write(File(dir, "course/course_state.json"), root))
            assertEquals((32 downTo 3).map { "Q$it" }, store.recentQuestionStems("oep", "M01"))
            assertTrue(store.recentQuestionStems("oep", "M02").isEmpty())
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun studyLogPreservesOfficialProgressAndReportStatus() {
        val dir = tmpDir()
        try {
            val tracks = JSONObject().put("theory", JSONObject()
                .put("unlocked_units", JSONArray().put("0.1").put("1.1"))
                .put("unit_best_scores", JSONObject().put("0.4", JSONObject().put("score", 82).put("grade", "pass"))))
            val music = JSONObject().put("stage", 1).put("tracks", tracks).put("sessions", JSONArray())
            val root = JSONObject()
                .put("active_course", "music")
                .put("enabled_courses", JSONArray().put("music").put("literature").put("english"))
                .put("courses", JSONObject().put("music", music))
            val stateFile = File(dir, "course/course_state.json")
            assertTrue(Store.write(stateFile, root))

            val store = CourseProgressStore(dir)
            assertEquals(1, store.stage("music"))
            assertTrue(store.isUnlocked("music", "theory", "1.1"))
            assertFalse(store.isUnlocked("music", "theory", "1.2"))

            val topic = CourseTopic("1.1", "练习单元", 1, "课程概要", "", emptyList(), emptyList())
            assertTrue(store.recordStudy("music", "音乐素养", "theory", topic, 30, "整理了节奏要点"))
            assertTrue(store.isStudied("music", "1.1", "theory"))
            assertFalse(store.isStudied("music", "1.1", "performance"))
            assertEquals(1, store.sessions("music", LocalDate.now().toString()).size)

            val report = store.beginReport("music", "音乐素养", LocalDate.now().toString(), "今日学习摘要")
            assertNotNull(report)
            assertFalse(store.reportSubmitted("music"))
            assertTrue(store.finishReport("music", report!!, true))
            assertTrue(store.reportSubmitted("music"))

            val after = Store.readObj(stateFile)!!
            assertEquals(1, after.optJSONObject("courses")?.optJSONObject("music")?.optInt("stage"))
            assertEquals(82, after.optJSONObject("courses")?.optJSONObject("music")
                ?.optJSONObject("tracks")?.optJSONObject("theory")?.optJSONObject("unit_best_scores")
                ?.optJSONObject("0.4")?.optInt("score"))

            assertTrue(store.selectCourse("oep"))
            assertTrue(store.setCourseEnabled("oep", false))
            assertTrue("music" in store.enabledCourses())
            assertEquals("music", store.activeCourse())
        } finally {
            dir.deleteRecursively()
        }
    }
}
