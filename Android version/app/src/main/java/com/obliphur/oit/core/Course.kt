package com.obliphur.oit.core

import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.UUID

data class CourseDefinition(
    val id: String,
    val name: String,
    val shortLabel: String,
    val description: String,
    val optional: Boolean,
    val defaultEnabled: Boolean,
    val tracks: List<String>,
)

data class CourseStage(val id: Int, val title: String, val summary: String)

data class CourseTopic(
    val id: String,
    val title: String,
    val stage: Int?,
    val outline: String,
    val teachingFocus: String,
    val prerequisites: List<String>,
    val mustMemorize: List<String>,
)

data class CourseCurriculum(
    val kind: String,
    val stages: List<CourseStage>,
    val topics: List<CourseTopic>,
)

fun JSONObject.questionText(text: String): String {
    val note = optString("question_prompt").trim().take(120)
    return if (note.isEmpty()) text else "【原出题提示词】$note\n$text"
}

object CourseCatalog {
    private val document by lazy { JSONObject(ToolProtocol.resource("course_catalog.json")) }

    fun courses(): List<CourseDefinition> = document.optJSONArray("courses")?.objects()?.map { item ->
        CourseDefinition(
            id = item.optString("id"),
            name = item.optString("name"),
            shortLabel = item.optString("short_label"),
            description = item.optString("description"),
            optional = item.optBoolean("optional"),
            defaultEnabled = item.optBoolean("default_enabled", true),
            tracks = item.optJSONArray("supports_tracks")?.strings().orEmpty(),
        )
    }.orEmpty()

    fun course(id: String): CourseDefinition? = courses().firstOrNull { it.id == id }

    fun curriculum(id: String): CourseCurriculum? {
        val raw = document.optJSONObject("curricula")?.optJSONObject(id) ?: return null
        val stages = raw.optJSONArray("stages")?.objects()?.mapNotNull { item ->
            val stageId = item.optInt("stage", -1)
            if (stageId < 0) null else CourseStage(
                id = stageId,
                title = item.optString("title"),
                summary = item.optString("summary"),
            )
        }.orEmpty()
        val source = raw.optJSONArray("units") ?: raw.optJSONArray("modules") ?: JSONArray()
        val topics = source.objects().map { item ->
            CourseTopic(
                id = item.optString("id"),
                title = item.optString("title"),
                stage = item.optInt("stage", -1).takeIf { it >= 0 },
                outline = item.optString("outline").ifBlank {
                    item.optString("summary").ifBlank { item.optString("focus").ifBlank { item.optString("objective") } }
                },
                teachingFocus = item.optString("teaching_focus").ifBlank {
                    listOf(item.optString("review_prompt"), item.optString("drill_focus"), item.optString("writing_focus"))
                        .filter { it.isNotBlank() }.joinToString("\n")
                },
                prerequisites = item.optJSONArray("prerequisites")?.strings().orEmpty(),
                mustMemorize = item.optJSONArray("must_memorize")?.strings().orEmpty(),
            )
        }.sortedWith(compareBy<CourseTopic>({ it.stage ?: 0 }, { it.id }))
        return CourseCurriculum(raw.optString("kind"), stages, topics)
    }

    fun stageMeta(id: String, stage: Int): CourseStage? = curriculum(id)?.stages?.firstOrNull { it.id == stage }

    fun defaultEnabledCourses(): List<String> = courses().filter { it.defaultEnabled }.map { it.id }
}

/** 安卓课程页的学习记录与桌面课程状态分开保存，避免把未评分的自学记录写成正式成绩。 */
class CourseProgressStore(private val dataDir: File) {
    private val courseDir = File(dataDir, "course")
    private val desktopStateFile = File(courseDir, "course_state.json")
    private val androidProgressFile = File(courseDir, "course_android_progress.json")

    /** 仅取同一模块的题干摘要，不携带作答、解析和评语。 */
    fun recentQuestionStems(courseId: String, topicId: String, includePrompts: Boolean = true): List<String> {
        val local = turns(courseId).asReversed()
            .filter { it.optString("unit") == topicId && it.optString("action") == "generate" }
            .map { row ->
                val stem = row.optString("reply").take(240)
                if (includePrompts) row.questionText(stem) else stem
            }
        val records = Store.readObj(desktopStateFile)?.optJSONObject("courses")
            ?.optJSONObject(courseId)?.optJSONObject("recent_questions")?.optJSONArray(topicId)
            ?: JSONArray()
        return (local + (records.length() - 1 downTo maxOf(0, records.length() - 30))
            .mapNotNull { index ->
                val row = records.optJSONObject(index) ?: return@mapNotNull null
                val stem = row.optString("stem").trim().take(240)
                if (includePrompts) row.questionText(stem) else stem
            }
        ).filter { it.isNotEmpty() }.distinct().take(30)
    }

    @Synchronized
    fun activeCourse(): String {
        val stored = Store.readObj(desktopStateFile)?.optString("active_course").orEmpty()
        val enabled = enabledCourses()
        return stored.takeIf { it in enabled } ?: enabled.firstOrNull().orEmpty()
    }

    @Synchronized
    fun enabledCourses(): Set<String> {
        val stored = Store.readObj(desktopStateFile)?.optJSONArray("enabled_courses")?.strings().orEmpty()
        return stored.filter { CourseCatalog.course(it) != null }.ifEmpty { CourseCatalog.defaultEnabledCourses() }.toSet()
    }

    @Synchronized
    fun selectCourse(courseId: String): Boolean {
        if (CourseCatalog.course(courseId) == null) return false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val enabled = enabledCourses().toMutableSet().apply { add(courseId) }
        root.put("active_course", courseId)
        root.put("enabled_courses", JSONArray(CourseCatalog.courses().map { it.id }.filter { it in enabled }))
        if (courseId == "oep") setOepEnabled(root, true)
        return Store.write(desktopStateFile, root)
    }

    @Synchronized
    fun setCourseEnabled(courseId: String, enabled: Boolean): Boolean {
        if (CourseCatalog.course(courseId) == null) return false
        val enabledIds = enabledCourses().toMutableSet()
        if (enabled) enabledIds.add(courseId) else enabledIds.remove(courseId)
        if (enabledIds.isEmpty()) return false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        if (root.optString("active_course") == courseId && !enabled) {
            root.put("active_course", CourseCatalog.courses().first { it.id in enabledIds }.id)
        }
        root.put("enabled_courses", JSONArray(CourseCatalog.courses().map { it.id }.filter { it in enabledIds }))
        if (courseId == "oep") setOepEnabled(root, enabled)
        return Store.write(desktopStateFile, root)
    }

    private fun setOepEnabled(root: JSONObject, enabled: Boolean) {
        val courses = root.optJSONObject("courses") ?: JSONObject().also { root.put("courses", it) }
        val oep = courses.optJSONObject("oep") ?: JSONObject()
            .put("version", 2)
            .put("selected_modules", JSONObject().put("oep", "M01").put("physics", "P01"))
            .put("difficulty_target", 25)
            .put("novelty_target", 20)
            .put("module_targets", JSONObject())
            .put("basic_mode", false)
            .put("basic_coverage", JSONObject())
            .put("indexes", JSONObject())
            .put("exercises", JSONObject())
            .put("history", JSONArray())
        oep.put("enabled", enabled)
        courses.put("oep", oep)
    }

    @Synchronized
    fun stage(courseId: String): Int = Store.readObj(desktopStateFile)
        ?.optJSONObject("courses")?.optJSONObject(courseId)?.optInt("stage", 0)?.coerceIn(0, 4) ?: 0

    @Synchronized
    fun unlockedUnits(courseId: String, track: String): Set<String> {
        val state = Store.readObj(desktopStateFile)?.optJSONObject("courses")
            ?.optJSONObject(courseId)?.optJSONObject("tracks")?.optJSONObject(track)
        return state?.optJSONArray("unlocked_units")?.strings()?.toSet().orEmpty().ifEmpty { setOf("0.1") }
    }

    @Synchronized
    fun isUnlocked(courseId: String, track: String, unitId: String): Boolean {
        if (track.isBlank() || track == "study") return true
        return unitId in unlockedUnits(courseId, track)
    }

    @Synchronized
    fun setActiveTopic(courseId: String, track: String, topicId: String) {
        val root = progressRoot()
        val course = courseProgress(root, courseId)
        val activeTopics = course.optJSONObject("active_topics") ?: JSONObject().also { course.put("active_topics", it) }
        val trackKey = track.ifBlank { "study" }
        activeTopics.put(trackKey, topicId)
        course.put("active_track", trackKey)
        Store.write(androidProgressFile, root)
    }

    @Synchronized
    fun activeTopic(courseId: String, track: String): String = progressRoot()
        .optJSONObject("courses")?.optJSONObject(courseId)?.optJSONObject("active_topics")
        ?.optString(track.ifBlank { "study" }).orEmpty()

    @Synchronized
    fun activeTrack(courseId: String): String = progressRoot()
        .optJSONObject("courses")?.optJSONObject(courseId)?.optString("active_track").orEmpty()

    @Synchronized
    fun recordStudy(courseId: String, courseName: String, track: String, topic: CourseTopic, minutes: Int, note: String): Boolean {
        if (minutes !in 1..720 || !isUnlocked(courseId, track, topic.id)) return false
        val now = LocalDateTime.now()
        val session = JSONObject()
            .put("id", "android_${UUID.randomUUID().toString().replace("-", "").take(10)}")
            .put("date", now.toLocalDate().toString())
            .put("ts", now.toString())
            .put("course", courseId)
            .put("course_name", courseName)
            .put("track", track)
            .put("unit", topic.id)
            .put("unit_title", topic.title)
            .put("minutes", minutes)
            .put("note", note.trim().take(1200))
        val root = progressRoot()
        val course = courseProgress(root, courseId)
        val sessions = course.optJSONArray("sessions") ?: JSONArray().also { course.put("sessions", it) }
        sessions.put(session)
        while (sessions.length() > MAX_SESSIONS) sessions.remove(0)
        val trackKey = track.ifBlank { "study" }
        course.put("active_track", trackKey)
        course.put("active_topics", (course.optJSONObject("active_topics") ?: JSONObject()).put(trackKey, topic.id))
        return Store.write(androidProgressFile, root)
    }

    @Synchronized
    fun sessions(courseId: String, date: String? = null): List<JSONObject> {
        val rows = progressRoot().optJSONObject("courses")?.optJSONObject(courseId)
            ?.optJSONArray("sessions")?.objects().orEmpty()
        return if (date == null) rows else rows.filter { it.optString("date") == date }
    }

    @Synchronized
    fun isStudied(courseId: String, topicId: String, track: String? = null): Boolean = sessions(courseId).any {
        it.optString("unit") == topicId && (track.isNullOrBlank() || it.optString("track") == track)
    }

    @Synchronized
    fun reportSubmitted(courseId: String, date: String = LocalDate.now().toString()): Boolean =
        progressRoot().optJSONObject("courses")?.optJSONObject(courseId)?.optJSONArray("reports")
            ?.objects()?.any { it.optString("date") == date && it.optBoolean("submitted") } == true

    @Synchronized
    fun beginReport(courseId: String, courseName: String, date: String, summary: String): String? {
        val root = progressRoot()
        val course = courseProgress(root, courseId)
        val reports = course.optJSONArray("reports") ?: JSONArray().also { course.put("reports", it) }
        val id = "android_${UUID.randomUUID().toString().replace("-", "").take(10)}"
        reports.put(JSONObject()
            .put("id", id)
            .put("course", courseId)
            .put("course_name", courseName)
            .put("date", date)
            .put("ts", LocalDateTime.now().toString())
            .put("summary_text", summary.take(8000))
            .put("status", "sending")
            .put("submitted", false))
        while (reports.length() > MAX_REPORTS) reports.remove(0)
        return id.takeIf { Store.write(androidProgressFile, root) }
    }

    @Synchronized
    fun finishReport(courseId: String, reportId: String, sent: Boolean): Boolean {
        val root = progressRoot()
        val reports = root.optJSONObject("courses")?.optJSONObject(courseId)?.optJSONArray("reports") ?: return false
        val report = reports.objects().firstOrNull { it.optString("id") == reportId } ?: return false
        report.put("status", if (sent) "sent" else "failed")
        report.put("submitted", sent)
        return Store.write(androidProgressFile, root)
    }

    /** 本机课堂记录独立于桌面正式考核和日报。 */
    private fun errorsFile(id: String) = File(courseDir, "android_errors_$id.json")

    fun mistakes(id: String) = Store.readObj(errorsFile(id))?.optJSONArray("items")?.objects().orEmpty()

    // 保留作答和评语，不将文学原文、参考答案或听写文本混入后续出题上下文。
    fun addMistake(id: String, track: String, unit: String, row: JSONObject): Boolean {
        val file = errorsFile(id)
        val root = if (file.exists()) Store.readObj(file) ?: return false else JSONObject()
        val items = root.optJSONArray("items") ?: JSONArray()
        val stem = row.questionText(row.getString("stem"))
        val detail = row.optJSONObject("english")?.optString("sentence").orEmpty()
        val title = if (detail.isBlank()) stem else "$stem · $detail"
        val old = items.objects().indexOfFirst {
            it.optString("track") == track && it.optString("unit") == unit && it.optString("stem") == title
        }
        if (old >= 0) items.remove(old)
        items.put(JSONObject().put("id", UUID.randomUUID().toString()).put("unit", unit).put("track", track)
            .put("date", LocalDate.now().toString()).put("stem", title).put("answer", row.optString("answer").take(4000))
            .put("feedback", row.optString("feedback")).put("score", row.getDouble("score"))
            .put("gates", row.getJSONArray("gates")))
        while (items.length() > 120) items.remove(0)
        return Store.write(file, root.put("items", items))
    }

    fun setReviewed(id: String, itemId: String, reviewed: Boolean): Boolean {
        val file = errorsFile(id)
        val root = Store.readObj(file) ?: return false
        val row = root.getJSONArray("items").objects().firstOrNull { it.optString("id") == itemId } ?: return false
        row.put("reviewed", reviewed)
        return Store.write(file, root)
    }

    private fun lessonFile(id: String) = File(courseDir, "android_lesson_$id.json")

    fun assessments(id: String): List<JSONObject> = Store.readObj(desktopStateFile)
        ?.optJSONObject("courses")?.optJSONObject(id)?.optJSONArray("sessions")?.objects().orEmpty()

    fun turns(id: String): List<JSONObject> =
        Store.readObj(lessonFile(id))?.optJSONArray("turns")?.objects().orEmpty()

    @Synchronized
    fun addTurn(id: String, track: String, unit: String, action: String, input: String, reply: String, questionPrompt: String = ""): Boolean {
        if (reply.isBlank()) return false
        val file = lessonFile(id)
        val root = Store.readObj(file) ?: JSONObject()
        val rows = root.optJSONArray("turns") ?: JSONArray()
        rows.put(JSONObject().put("unit", unit).put("track", track).put("action", action)
            .put("question_prompt", questionPrompt.trim().take(120))
            .put("input", input).put("reply", reply).put("date", LocalDate.now().toString()))
        while (rows.length() > 120) rows.remove(0)
        return Store.write(file, root.put("turns", rows))
    }

    @Synchronized
    fun rememberPractice(id: String, track: String, unit: String, stems: List<String>, questionPrompt: String = ""): Boolean {
        val file = lessonFile(id)
        val root = Store.readObj(file) ?: JSONObject()
        val rows = root.optJSONArray("turns") ?: JSONArray()
        stems.forEach { stem ->
            rows.put(JSONObject().put("unit", unit).put("track", track).put("action", "generate")
                .put("question_prompt", questionPrompt.trim().take(120))
                .put("source", "practice").put("input", tr("沉浸练习")).put("reply", stem)
                .put("date", LocalDate.now().toString()))
        }
        while (rows.length() > 120) rows.remove(0)
        return Store.write(file, root.put("turns", rows))
    }

    fun teacherSettings(): JSONObject = progressRoot().optJSONObject("teacher") ?: JSONObject()

    @Synchronized
    fun saveTeacher(settings: JSONObject): Boolean =
        Store.write(androidProgressFile, progressRoot().put("teacher", settings))

    private fun progressRoot(): JSONObject = Store.readObj(androidProgressFile) ?: JSONObject().put("courses", JSONObject())

    private fun courseProgress(root: JSONObject, courseId: String): JSONObject {
        val courses = root.optJSONObject("courses") ?: JSONObject().also { root.put("courses", it) }
        return courses.optJSONObject(courseId) ?: JSONObject().also { courses.put(courseId, it) }
    }

    companion object {
        const val PROGRESS_FILE = "course_android_progress.json"
        private const val MAX_SESSIONS = 500
        private const val MAX_REPORTS = 100
    }
}
