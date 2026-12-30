package com.obliphur.oit.core

import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit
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

data class GaokaoLesson(
    val index: Int,
    val total: Int,
    val id: String,
    val moduleId: String,
    val kind: String,
    val title: String,
    val goal: String,
    val summary: String,
    val pitfall: String,
    val memoryIds: List<String>,
    val status: String,
    val note: String,
    val completedAt: String,
    val passedBy: String,
    val reviewCount: Int,
    val mastery: JSONObject = JSONObject(),
    val studio: JSONObject = JSONObject(),
    val prerequisites: List<String> = emptyList(),
)

data class GaokaoTrack(
    val moduleId: String,
    val lessons: List<GaokaoLesson>,
    val completed: Int,
    val total: Int,
    val currentLessonId: String,
    val nextLessonId: String,
    val allDone: Boolean,
)

data class ParsedLessonMarkers(
    val reply: String,
    val passed: Boolean,
    val note: String,
)

private val LESSON_NOTE_RE = Regex("\\[LESSON_NOTE]([\\s\\S]*?)\\[/LESSON_NOTE]", RegexOption.IGNORE_CASE)
private val LESSON_PASS_RE = Regex("\\[LESSON_PASS]", RegexOption.IGNORE_CASE)

fun parseLessonMarkers(text: String): ParsedLessonMarkers {
    val notes = LESSON_NOTE_RE.findAll(text).map { it.groupValues[1].trim() }.filter { it.isNotEmpty() }.toList()
    val note = notes.joinToString("\n").trim().take(2000)
    val passed = LESSON_PASS_RE.containsMatchIn(text)
    val cleaned = LESSON_PASS_RE.replace(LESSON_NOTE_RE.replace(text, ""), "").trim()
    return ParsedLessonMarkers(cleaned, passed, note)
}

private fun <T> packMemoryChunks(items: List<T>): List<List<T>> {
    val n = items.size
    if (n == 0) return emptyList()
    if (n <= 5) return listOf(items)
    val k = (n + 4) / 5
    val base = n / k
    val rem = n % k
    val out = ArrayList<List<T>>(k)
    var pos = 0
    for (i in 0 until k) {
        val sz = base + if (i < rem) 1 else 0
        out.add(items.subList(pos, pos + sz))
        pos += sz
    }
    return out
}

fun JSONObject.questionText(text: String): String {
    val note = optString("question_prompt").trim().take(120)
    return if (note.isEmpty()) text else "【原出题提示词】$note\n$text"
}

object CourseCatalog {
    private val document by lazy { JSONObject(ToolProtocol.resource("course_catalog.json")) }
    val stage0TrialOnly: Boolean get() = com.obliphur.oit.BuildConfig.STAGE0_TRIAL_ONLY
    fun stageIsOpen(courseId: String, stage: Int) = courseId !in setOf("music", "literature", "english") || !stage0TrialOnly || stage <= 0
    fun unitIsOpen(courseId: String, unitId: String): Boolean {
        val match = Regex("^(\\d+)\\.(?:\\d+|exam)$").matchEntire(unitId) ?: return !Regex("^\\d+\\.").containsMatchIn(unitId)
        return stageIsOpen(courseId, match.groupValues[1].toIntOrNull() ?: 99)
    }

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

/** 仅旧档没有阶段列表时，总通过标志才特指第 0 阶段。 */
internal fun JSONObject.passedExamStages(): Set<Int> {
    if (!has("exams_passed") && optBoolean("exam_passed")) return setOf(0)
    return optJSONArray("exams_passed")?.strings().orEmpty().mapNotNull { it.toIntOrNull() }
        .filter { it >= 0 }.toSet()
}

/** 安卓课程页的学习记录与桌面课程状态分开保存，避免把未评分的自学记录写成正式成绩。 */
class CourseProgressStore(private val dataDir: File) {
    private val courseDir = File(dataDir, "course")
    private val desktopStateFile = File(courseDir, "course_state.json")
    private val androidProgressFile = File(courseDir, "course_android_progress.json")

    /** 仅取同一模块的题干摘要（默认最新 5 题供出题防重复），不携带作答、解析和评语。 */
    fun recentQuestionStems(courseId: String, topicId: String, includePrompts: Boolean = true, limit: Int = 5): List<String> {
        val cap = limit.coerceIn(1, 30)
        val local = turns(courseId).asReversed()
            .filter { it.optString("unit") == topicId && it.optString("action") == "generate" }
            .map { row ->
                val stem = row.optString("reply").take(240)
                if (includePrompts) row.questionText(stem) else stem
            }
        val records = Store.readObjCached(desktopStateFile)?.optJSONObject("courses")
            ?.optJSONObject(courseId)?.optJSONObject("recent_questions")?.optJSONArray(topicId)
            ?: JSONArray()
        return (local + (records.length() - 1 downTo maxOf(0, records.length() - 30))
            .mapNotNull { index ->
                val row = records.optJSONObject(index) ?: return@mapNotNull null
                val stem = row.optString("stem").trim().take(240)
                if (includePrompts) row.questionText(stem) else stem
            }
        ).filter { it.isNotEmpty() }.distinct().take(cap)
    }

    @Synchronized
    fun activeCourse(): String {
        val stored = Store.readObjCached(desktopStateFile)?.optString("active_course").orEmpty()
        val enabled = enabledCourses()
        return stored.takeIf { it in enabled } ?: enabled.firstOrNull().orEmpty()
    }

    @Synchronized
    fun adaptiveTeachingEnabled(): Boolean {
        val root = Store.readObjCached(desktopStateFile) ?: return true
        return if (root.has("adaptive_teaching")) root.optBoolean("adaptive_teaching", true) else true
    }

    fun setAdaptiveTeaching(enabled: Boolean): Boolean = synchronized(lessonLock) {
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        root.put("adaptive_teaching", enabled)
        root.put("adaptive_teaching_updated_at", System.currentTimeMillis())
        Store.write(desktopStateFile, root)
    }

    @Synchronized
    fun enabledCourses(): Set<String> {
        val stored = Store.readObjCached(desktopStateFile)?.optJSONArray("enabled_courses")?.strings().orEmpty()
        return stored.filter { CourseCatalog.course(it) != null }.ifEmpty { CourseCatalog.defaultEnabledCourses() }.toSet()
    }

    fun selectCourse(courseId: String): Boolean = synchronized(lessonLock) {
        if (CourseCatalog.course(courseId) == null) return@synchronized false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val enabled = enabledCourses().toMutableSet().apply { add(courseId) }
        root.put("active_course", courseId)
        root.put("enabled_courses", JSONArray(CourseCatalog.courses().map { it.id }.filter { it in enabled }))
        if (courseId == "oep") setOepEnabled(root, true)
        Store.write(desktopStateFile, root)
    }

    fun setCourseEnabled(courseId: String, enabled: Boolean): Boolean = synchronized(lessonLock) {
        if (CourseCatalog.course(courseId) == null) return@synchronized false
        val enabledIds = enabledCourses().toMutableSet()
        if (enabled) enabledIds.add(courseId) else enabledIds.remove(courseId)
        if (enabledIds.isEmpty()) return@synchronized false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        if (root.optString("active_course") == courseId && !enabled) {
            root.put("active_course", CourseCatalog.courses().first { it.id in enabledIds }.id)
        }
        root.put("enabled_courses", JSONArray(CourseCatalog.courses().map { it.id }.filter { it in enabledIds }))
        if (courseId == "oep") setOepEnabled(root, enabled)
        Store.write(desktopStateFile, root)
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
    fun stage(courseId: String): Int {
        val saved = Store.readObjCached(desktopStateFile)?.optJSONObject("courses")?.optJSONObject(courseId)?.optInt("stage", 0)?.coerceIn(0, 4) ?: 0
        return if (CourseCatalog.stage0TrialOnly && courseId in setOf("music", "literature", "english")) 0 else saved
    }

    @Synchronized
    fun unlockedUnits(courseId: String, track: String): Set<String> {
        val state = Store.readObjCached(desktopStateFile)?.optJSONObject("courses")
            ?.optJSONObject(courseId)?.optJSONObject("tracks")?.optJSONObject(track)
        return state?.optJSONArray("unlocked_units")?.strings()?.filter { CourseCatalog.unitIsOpen(courseId, it) }?.toSet().orEmpty().ifEmpty { setOf("0.1") }
    }

    @Synchronized
    fun isUnlocked(courseId: String, track: String, unitId: String): Boolean {
        if (!CourseCatalog.unitIsOpen(courseId, unitId)) return false
        if (track.isBlank() || track == "study") return true
        return unitId in unlockedUnits(courseId, track)
    }

    @Synchronized
    fun setActiveTopic(courseId: String, track: String, topicId: String) {
        if (!CourseCatalog.unitIsOpen(courseId, topicId)) return
        val root = progressRoot()
        val course = courseProgress(root, courseId)
        val activeTopics = course.optJSONObject("active_topics") ?: JSONObject().also { course.put("active_topics", it) }
        val trackKey = track.ifBlank { "study" }
        activeTopics.put(trackKey, topicId)
        course.put("active_track", trackKey)
        Store.write(androidProgressFile, root)
    }

    @Synchronized
    fun activeTopic(courseId: String, track: String): String = progressRead()
        .optJSONObject("courses")?.optJSONObject(courseId)?.optJSONObject("active_topics")
        ?.optString(track.ifBlank { "study" }).orEmpty()

    @Synchronized
    fun activeTrack(courseId: String): String = progressRead()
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

    fun stage0Attempts(courseId: String): JSONObject = synchronized(lessonLock) {
        normalizedStage0Tasks(Store.readObjCached(desktopStateFile)?.optJSONObject("stage0_trials")?.optJSONObject(courseId))
    }

    fun stage0TrialExamReady(courseId: String): Boolean = synchronized(lessonLock) {
        val pack = stage0Pack.optJSONObject(courseId) ?: return@synchronized false
        val units = pack.optJSONObject("units") ?: return@synchronized false
        val required = buildSet {
            units.keys().forEach { unitId ->
                units.optJSONObject(unitId)?.optJSONArray("independent_tasks")?.objects()?.forEach { add(it.optString("id")) }
            }
        }.filter { it.isNotBlank() }.toSet()
        val attempts = stage0Attempts(courseId)
        required.isNotEmpty() && required.all { taskId ->
            val row = attempts.optJSONObject(taskId)
            row != null && row.optString("task_kind", "independent") == "independent" &&
                (row.has("submitted_at") || row.has("updated_at"))
        }
    }

    private fun stage0NowIso(): String = Instant.now().truncatedTo(ChronoUnit.SECONDS).toString()

    private fun parseStage0Instant(raw: String): Instant? {
        val text = raw.trim()
        if (text.isBlank()) return null
        return runCatching { Instant.parse(text) }.getOrNull()
            ?: runCatching { OffsetDateTime.parse(text).toInstant() }.getOrNull()
            ?: runCatching { LocalDateTime.parse(text).atZone(ZoneId.systemDefault()).toInstant() }.getOrNull()
    }

    private fun stage0FirstIndependent(row: JSONObject): Boolean {
        if (row.has("first_independent")) return row.optBoolean("first_independent")
        if (!row.optBoolean("reference_opened")) return true
        // 旧界面只允许交稿后查看参考，同秒复盘也算独立提交。
        val submitted = parseStage0Instant(row.optString("submitted_at").ifBlank { row.optString("updated_at") })
        val opened = parseStage0Instant(row.optString("reference_opened_at"))
        return submitted != null && opened != null && submitted <= opened
    }

    private val stage0VersionOrder = compareBy<JSONObject>(
        { parseStage0Instant(it.optString("updated_at")) ?: Instant.MIN },
        { it.optString("updated_at") }, { it.optString("answer") },
    )

    // 与桌面端按 UTF-16 码元比较，复盘状态和历史不参与同版本决胜。
    private val stage0TaskOrder = stage0VersionOrder.thenComparator { a, b ->
        for (field in listOf("content_version", "task_id", "unit_id", "task_kind", "material_family", "prompt")) {
            val cmp = a.optString(field).compareTo(b.optString(field))
            if (cmp != 0) return@thenComparator cmp
        }
        for (field in listOf("criteria", "skill_ids")) {
            val left = a.optJSONArray(field)?.strings().orEmpty()
            val right = b.optJSONArray(field)?.strings().orEmpty()
            for (i in 0 until minOf(left.size, right.size)) {
                val cmp = left[i].compareTo(right[i])
                if (cmp != 0) return@thenComparator cmp
            }
            if (left.size != right.size) return@thenComparator left.size.compareTo(right.size)
        }
        0
    }

    /** 展开旧版嵌套历史，只投影修订三字段，不复制整棵历史树。 */
    private fun stage0History(current: JSONObject, sources: List<JSONObject>): JSONArray {
        val pending = sources.toMutableList()
        val revisions = mutableMapOf<Pair<String, String>, JSONObject>()
        val active = current.optString("updated_at") to current.optString("answer")
        while (pending.isNotEmpty()) {
            val row = pending.removeAt(pending.lastIndex)
            row.optJSONArray("history")?.let { pending.addAll(it.objects()) }
            val key = row.optString("updated_at") to row.optString("answer")
            if (key.second.isEmpty() || key == active) continue
            val item = revisions.getOrPut(key) {
                JSONObject().put("answer", key.second).put("updated_at", key.first).put("reference_opened", false)
            }
            if (row.optBoolean("reference_opened")) item.put("reference_opened", true)
        }
        return JSONArray(revisions.values.sortedWith(stage0VersionOrder).takeLast(12))
    }

    private fun mergeStage0Trial(row: JSONObject, old: JSONObject? = null): JSONObject {
        val rows = listOfNotNull(old, row)
        val winner = rows.maxWithOrNull(stage0TaskOrder)!!
        val merged = JSONObject()
        winner.keys().forEach { if (it != "history") merged.put(it, winner.opt(it)) }
        fun earliest(key: String) = rows.map { it.optString(key) }.filter { it.isNotEmpty() }
            .minWithOrNull(compareBy<String>({ parseStage0Instant(it) ?: Instant.MAX }, { it })).orEmpty()
        val submitted = earliest("submitted_at")
        if (submitted.isNotEmpty()) merged.put("submitted_at", submitted)
        merged.put("first_independent", rows.filter { submitted.isEmpty() || it.optString("submitted_at") == submitted }
            .all(::stage0FirstIndependent))
        val opened = rows.any { it.optBoolean("reference_opened") }
        merged.put("reference_opened", opened).put("reference_opened_at", earliest("reference_opened_at"))
        if (opened) merged.put("feedback_state", "reference_opened")
        return merged.put("history", stage0History(winner, rows))
    }

    private fun normalizedStage0Tasks(tasks: JSONObject?): JSONObject {
        val out = JSONObject()
        if (tasks != null) tasks.keys().forEach { tid ->
            tasks.optJSONObject(tid)?.let { out.put(tid, mergeStage0Trial(it)) }
        }
        return out
    }

    fun markStage0Reference(courseId: String, taskId: String): Boolean = synchronized(lessonLock) {
        val root = Store.readObj(desktopStateFile) ?: return@synchronized false
        val tasks = root.optJSONObject("stage0_trials")?.optJSONObject(courseId) ?: return@synchronized false
        val row = mergeStage0Trial(tasks.optJSONObject(taskId) ?: return@synchronized false)
        if (!row.has("submitted_at") && !row.has("updated_at")) return@synchronized false
        row.put("reference_opened", true).put("feedback_state", "reference_opened")
        if (row.optString("reference_opened_at").isBlank()) row.put("reference_opened_at", stage0NowIso())
        tasks.put(taskId, row)
        Store.write(desktopStateFile, root)
    }

    /** 从 IO 线程调用。只在拼装和提交快照时持锁，等待磁盘期间允许 UI 继续读取。 */
    fun saveStage0AttemptResult(
        courseId: String, taskId: String, answer: String, unitId: String = "", taskKind: String = "independent",
        requiredIndependentCount: Int = 0, materialFamily: String = "", prompt: String = "",
        criteria: List<String> = emptyList(), skillIds: List<String> = emptyList(),
        contentVersion: String = "stage0-2026.1",
    ): String? {
        if (courseId !in setOf("music", "literature", "english") || taskId.isBlank() || answer.isBlank()) {
            return "invalid_trial_attempt"
        }
        val kind = taskKind.trim().lowercase().ifBlank { "independent" }
        val receipt = synchronized(lessonLock) {
            val root = Store.readObj(desktopStateFile) ?: JSONObject()
            val trials = root.optJSONObject("stage0_trials") ?: JSONObject().also { root.put("stage0_trials", it) }
            val course = trials.optJSONObject(courseId) ?: JSONObject().also { trials.put(courseId, it) }
            val old = course.optJSONObject(taskId)
            val nowInstant = Instant.now().truncatedTo(ChronoUnit.SECONDS)
            if (kind == "retest") {
                val independent = course.keys().asSequence().mapNotNull { course.optJSONObject(it) }
                    .filter { it.optString("unit_id") == unitId && it.optString("task_kind", "independent") == "independent" }
                    .toList()
                val independentIds = independent.map { it.optString("task_id") }.filter { it.isNotBlank() }.toSet()
                val completedCount = if (independentIds.isNotEmpty()) independentIds.size else independent.size
                if (independent.isEmpty() || (requiredIndependentCount > 0 && completedCount < requiredIndependentCount)) {
                    return "retest_requires_independent"
                }
                // 按首次提交时间 submitted_at 计算 24h 冷却，修订不再重置倒计时
                val parsedTimes = independent.map {
                    val base = it.optString("submitted_at").ifBlank { it.optString("updated_at") }
                    parseStage0Instant(base)
                }
                if (parsedTimes.isEmpty() || parsedTimes.any { it == null }) return "retest_not_due"
                val latest = parsedTimes.filterNotNull().maxOrNull() ?: return "retest_not_due"
                if (nowInstant.isBefore(latest.plus(24, ChronoUnit.HOURS))) return "retest_not_due"
            }
            if (unitId == "0.exam" && !stage0TrialExamReady(courseId)) {
                return "stage0_exam_requires_independent"
            }
            val now = nowInstant.toString()
            val version = contentVersion.trim().ifBlank { "stage0-2026.2" }
            val prevRefOpened = old?.optBoolean("reference_opened", false) == true
            val prevRefAt = old?.optString("reference_opened_at").orEmpty()
            val row = JSONObject().put("task_id", taskId.take(100)).put("unit_id", unitId.take(20))
                .put("task_kind", kind).put("material_family", materialFamily.take(120)).put("prompt", prompt.take(1000))
                .put("criteria", JSONArray(criteria.take(12))).put("skill_ids", JSONArray(skillIds.take(12)))
                .put("answer", answer.take(8000)).put("updated_at", now)
                .put("submitted_at", old?.optString("submitted_at").orEmpty().ifBlank { now })
                .put("first_independent", old?.let(::stage0FirstIndependent) ?: true)
                .put("reference_opened", prevRefOpened)
                .put("reference_opened_at", prevRefAt)
                .put("feedback_state", if (prevRefOpened) "reference_opened" else "submitted")
                .put("content_version", version)
            val sources = if (old != null && old.optString("answer") != row.optString("answer")) listOf(old)
                else old?.optJSONArray("history")?.objects().orEmpty()
            course.put(taskId.take(100), row.put("history", stage0History(row, sources)))
            Store.submit(desktopStateFile, root)
        }
        return if (receipt?.await() == true) null else "save_failed"
    }

    fun saveStage0Attempt(courseId: String, taskId: String, answer: String, unitId: String = "", taskKind: String = "independent",
                          requiredIndependentCount: Int = 0, materialFamily: String = "", prompt: String = "",
                          criteria: List<String> = emptyList(), skillIds: List<String> = emptyList()): Boolean =
        saveStage0AttemptResult(
            courseId, taskId, answer, unitId, taskKind, requiredIndependentCount,
            materialFamily, prompt, criteria, skillIds,
        ) == null

    /** 兼容桌面写入的旧记录：补齐 id / created_at / practice_mode，并保留 Android 旧字段别名。 */
    private fun normalizePracticeLog(cid: String, uid: String, row: JSONObject): JSONObject {
        val out = JSONObject(row.toString())
        val mode = out.optString("practice_mode").ifBlank { out.optString("mode") }.ifBlank { "similar" }
        val created = out.optString("created_at").ifBlank { out.optString("ts") }
        if (out.optString("practice_mode").isBlank()) out.put("practice_mode", mode)
        if (out.optString("mode").isBlank()) out.put("mode", mode)
        if (out.optString("created_at").isBlank()) out.put("created_at", created)
        if (out.optString("ts").isBlank()) out.put("ts", created)
        if (out.optString("id").isBlank()) {
            val seed = listOf(
                cid, uid, created, mode, out.optString("task_type"), out.optString("source"),
                out.optString("material_ref"), out.optString("score"),
            ).joinToString("|")
            out.put("id", "pl_" + UUID.nameUUIDFromBytes(seed.toByteArray()).toString().replace("-", "").take(10))
        }
        if (out.optString("course").isBlank()) out.put("course", cid)
        if (out.optString("unit_id").isBlank()) out.put("unit_id", uid)
        if (!out.has("skill_ids")) out.put("skill_ids", JSONArray())
        if (!out.optDouble("score").isFinite()) out.remove("score")
        if (!out.has("done_ids")) out.put("done_ids", JSONArray())
        return out
    }

    /** 追加一条单元循环练习记录到 unit_practice_logs（绝不覆盖 stage0_trials 结业记录）。单课每单元最多保留最近 60 条。 */
    fun appendUnitPracticeLog(
        courseId: String,
        unitId: String,
        mode: String,
        source: String,
        score: Double? = null,
        assisted: Boolean = false,
        novel: Boolean = true,
        weakTags: List<String> = emptyList(),
        taskType: String = "",
        materialRef: String = "",
        durationSec: Int = 0,
        skillIds: List<String> = emptyList(),
        doneIds: List<String> = emptyList(),
    ): Boolean = synchronized(lessonLock) {
        val cid = courseId.trim().lowercase()
        val uid = unitId.trim().ifBlank { "0.1" }.take(24)
        if (cid !in setOf("music", "literature", "english")) return@synchronized false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val logsRoot = root.optJSONObject("unit_practice_logs") ?: JSONObject().also { root.put("unit_practice_logs", it) }
        val courseLogs = logsRoot.optJSONObject(cid) ?: JSONObject().also { logsRoot.put(cid, it) }
        val arr = courseLogs.optJSONArray(uid) ?: JSONArray().also { courseLogs.put(uid, it) }
        val now = stage0NowIso()
        val pm = mode.trim().ifBlank { "similar" }.take(32)
        val entry = JSONObject()
            .put("id", "pl_" + UUID.randomUUID().toString().replace("-", "").take(10))
            .put("created_at", now)
            .put("ts", now)
            .put("course", cid)
            .put("unit_id", uid)
            .put("practice_mode", pm)
            .put("mode", pm)
            .put("source", source.trim().ifBlank { "local" }.take(40))
            .put("assisted", assisted)
            .put("novel", novel)
            .put("skill_ids", JSONArray(skillIds.map { it.trim().take(120) }.filter { it.isNotBlank() }.take(12)))
            .put("weak_tags", JSONArray(weakTags.map { it.trim().take(160) }.filter { it.isNotBlank() }.take(12)))
            .put("task_type", taskType.trim().take(40))
            .put("material_ref", materialRef.trim().take(160))
            .put("duration_sec", durationSec.coerceAtLeast(0))
            .put("done_ids", JSONArray(doneIds.map { it.trim().take(100) }.filter { it.isNotBlank() }.take(20)))
        if (score != null && score.isFinite()) {
            entry.put("score", score.coerceIn(0.0, 100.0))
        }
        arr.put(entry)
        while (arr.length() > 60) arr.remove(0)
        Store.write(desktopStateFile, root)
    }

    /** 读取指定课程（可选单元）的循环练习日志（按时间升序返回，兼容桌面字段）。 */
    @Synchronized
    fun unitPracticeLogs(courseId: String, unitId: String? = null): List<JSONObject> {
        val cid = courseId.trim().lowercase()
        val courseLogs = Store.readObjCached(desktopStateFile)
            ?.optJSONObject("unit_practice_logs")
            ?.optJSONObject(cid) ?: return emptyList()
        val pairs = mutableListOf<Pair<String, JSONObject>>()
        if (!unitId.isNullOrBlank()) {
            val uid = unitId.trim()
            courseLogs.optJSONArray(uid)?.objects().orEmpty().forEach { pairs.add(uid to it) }
        } else {
            courseLogs.keys().forEach { uid ->
                courseLogs.optJSONArray(uid)?.objects().orEmpty().forEach { pairs.add(uid to it) }
            }
        }
        return pairs.map { (uid, row) -> normalizePracticeLog(cid, uid, row) }
            .sortedBy { parseStage0Instant(it.optString("created_at")) ?: Instant.EPOCH }
    }

    /** 只用本单元的已答题记录，包含其他设备同步过来的题。 */
    fun englishDoneIds(unitId: String): Set<String> = unitPracticeLogs("english", unitId)
        .flatMap { it.optJSONArray("done_ids")?.strings().orEmpty() }
        .filter { it.isNotBlank() }.toSet()

    /** 提取指定课程（可选单元）近期循环练习记录的薄弱标签。 */
    @Synchronized
    fun stage0RecentWeakTags(courseId: String, unitId: String? = null, limit: Int = 6): List<String> {
        val counts = LinkedHashMap<String, Int>()
        unitPracticeLogs(courseId, unitId).takeLast(20).forEach { row ->
            row.optJSONArray("weak_tags")?.strings().orEmpty().forEach { tag ->
                val clean = tag.trim()
                if (clean.isNotBlank()) counts[clean] = (counts[clean] ?: 0) + 1
            }
        }
        return counts.entries.sortedByDescending { it.value }.map { it.key }.take(limit)
    }

    /** 计算 Stage 0 四项试学指标轻量快照（独立进度/首次无参考率、延后复测完成与均字数、陌生练习次数、用时比）。 */
    fun stage0TrialMetrics(courseId: String): JSONObject = synchronized(lessonLock) {
        val packRoot = stage0Pack
        val pack = packRoot.optJSONObject(courseId) ?: JSONObject()
        val units = pack.optJSONObject("units") ?: JSONObject()
        val attempts = stage0Attempts(courseId)

        var indepTotal = 0
        var indepDone = 0
        var firstIndepClean = 0
        var retestDone = 0
        var retestCharSum = 0
        var estStudyMin = 0

        units.keys().forEach { uid ->
            val uObj = units.optJSONObject(uid) ?: return@forEach
            val indepArr = uObj.optJSONArray("independent_tasks") ?: JSONArray()
            indepTotal += indepArr.length()
            var unitTouched = false
            repeat(indepArr.length()) { i ->
                val tid = indepArr.optJSONObject(i)?.optString("id").orEmpty()
                val row = attempts.optJSONObject(tid)
                if (row != null && (row.has("submitted_at") || row.has("updated_at"))) {
                    indepDone++
                    unitTouched = true
                    if (stage0FirstIndependent(row)) firstIndepClean++
                }
            }
            if (unitTouched) estStudyMin += uObj.optInt("estimated_minutes", 35).coerceAtLeast(15)
            val retArr = uObj.optJSONArray("delayed_retests") ?: JSONArray()
            repeat(retArr.length()) { i ->
                val tid = retArr.optJSONObject(i)?.optString("id").orEmpty()
                val row = attempts.optJSONObject(tid)
                if (row != null && (row.has("submitted_at") || row.has("updated_at"))) {
                    retestDone++
                    retestCharSum += row.optString("answer").trim().length
                }
            }
        }

        val logs = unitPracticeLogs(courseId)
        val novelCount = logs.count { it.optBoolean("novel", false) }
        val totalPracticeMin = logs.sumOf { it.optInt("duration_sec", 0) } / 60.0
        val firstIndepRate = if (indepDone > 0) (firstIndepClean.toDouble() * 100.0 / indepDone.toDouble()) else 0.0
        val retestAvgChars = if (retestDone > 0) (retestCharSum.toDouble() / retestDone.toDouble()) else 0.0
        val timeRatio = if (estStudyMin > 0) (totalPracticeMin / estStudyMin.toDouble()) else 0.0

        JSONObject()
            .put("independent_done", indepDone)
            .put("independent_total", indepTotal)
            .put("first_independent_rate", Math.round(firstIndepRate).toInt())
            .put("retest_done", retestDone)
            .put("retest_avg_chars", Math.round(retestAvgChars).toInt())
            .put("novel_practice_count", novelCount)
            .put("practice_log_count", logs.size)
            .put("practice_minutes_logged", Math.round(totalPracticeMin).toInt())
            .put("time_ratio", Math.round(timeRatio * 100.0) / 100.0)
    }

    @Synchronized
    fun sessions(courseId: String, date: String? = null): List<JSONObject> {
        val rows = progressRead().optJSONObject("courses")?.optJSONObject(courseId)
            ?.optJSONArray("sessions")?.objects().orEmpty()
        return if (date == null) rows else rows.filter { it.optString("date") == date }
    }

    @Synchronized
    fun isStudied(courseId: String, topicId: String, track: String? = null): Boolean = sessions(courseId).any {
        it.optString("unit") == topicId && (track.isNullOrBlank() || it.optString("track") == track)
    }

    @Synchronized
    fun reportSubmitted(courseId: String, date: String = LocalDate.now().toString()): Boolean =
        progressRead().optJSONObject("courses")?.optJSONObject(courseId)?.optJSONArray("reports")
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

    fun mistakes(id: String) = Store.readObjCached(errorsFile(id))?.optJSONArray("items")?.objects().orEmpty()

    // 保留作答和评语，不将文学原文、参考答案或听写文本混入后续出题上下文。
    fun addMistake(id: String, track: String, unit: String, row: JSONObject): Boolean {
        val file = errorsFile(id)
        val root = Store.readObj(file) ?: if (file.exists()) return false else JSONObject()
        val items = root.optJSONArray("items") ?: JSONArray()
        val stem = row.questionText(row.getString("stem"))
        val detail = row.optJSONObject("english")?.optString("sentence").orEmpty()
        val title = if (detail.isBlank()) stem else "$stem · $detail"
        val old = items.objects().indexOfFirst {
            it.optString("track") == track && it.optString("unit") == unit && it.optString("stem") == title
        }
        if (old >= 0) items.remove(old)
        val entry = JSONObject().put("id", UUID.randomUUID().toString()).put("unit", unit).put("track", track)
            .put("date", LocalDate.now().toString()).put("stem", title).put("answer", row.optString("answer").take(4000))
            .put("feedback", row.optString("feedback")).put("score", row.getDouble("score"))
            .put("gates", row.getJSONArray("gates"))
        val copyKeys = listOf(
            "user_image_refs", "first_image_refs", "question_image_refs",
            "submission_mode", "image_hashes", "annotation_overlay", "sub_tags",
            "origin_img_ref", "corrected_img_ref", "recognized_answer",
            "first_error_summary", "image_count", "transcription",
        )
        for (key in copyKeys) {
            if (!row.has(key) || row.isNull(key)) continue
            val v = row.opt(key) ?: continue
            val copied = when (v) {
                is JSONArray -> JSONArray(v.toString())
                is JSONObject -> JSONObject(v.toString())
                else -> v
            }
            entry.put(key, copied)
        }
        items.put(entry)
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

    fun assessments(id: String): List<JSONObject> = Store.readObjCached(desktopStateFile)
        ?.optJSONObject("courses")?.optJSONObject(id)?.optJSONArray("sessions")?.objects().orEmpty()

    fun turns(id: String): List<JSONObject> =
        Store.readObjCached(lessonFile(id))?.optJSONArray("turns")?.objects().orEmpty()

    @Synchronized
    fun addTurn(
        id: String,
        track: String,
        unit: String,
        action: String,
        input: String,
        reply: String,
        questionPrompt: String = "",
        questionImageRefs: JSONArray? = null,
        userImageRefs: JSONArray? = null,
    ): Boolean {
        if (reply.isBlank()) return false
        val file = lessonFile(id)
        val root = Store.readObj(file) ?: JSONObject()
        val rows = root.optJSONArray("turns") ?: JSONArray()
        val row = JSONObject().put("unit", unit).put("track", track).put("action", action)
            .put("question_prompt", questionPrompt.trim().take(120))
            .put("input", input).put("reply", reply).put("date", LocalDate.now().toString())
        if (questionImageRefs != null && questionImageRefs.length() > 0) {
            row.put("question_image_refs", questionImageRefs)
        }
        if (userImageRefs != null && userImageRefs.length() > 0) {
            row.put("user_image_refs", userImageRefs)
        }
        rows.put(row)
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

    fun teacherSettings(): JSONObject = progressRead().optJSONObject("teacher") ?: JSONObject()

    @Synchronized
    fun saveTeacher(settings: JSONObject): Boolean =
        Store.write(androidProgressFile, progressRoot().put("teacher", settings))

    fun isGaokao(courseId: String): Boolean = courseId in GAOKAO_IDS

    internal fun resume(id: String): CourseResume? {
        if (!isGaokao(id)) return null
        val saved = CourseResumeStore(dataDir, id).read() ?: return null
        if (saved.kind == "practice") return saved
        if (saved.kind != "check") return null
        val topic = CourseCatalog.curriculum(id)?.topics?.find { it.id == saved.module } ?: return null
        return saved.takeIf { gaokaoTrack(id, topic).lessons.any(saved::matches) }
    }

    internal fun saveCheckDraft(
        id: String,
        lesson: GaokaoLesson,
        text: String,
        draftImages: List<JSONObject> = emptyList(),
    ): Boolean = synchronized(lessonLock) {
        if (!isGaokao(id) || !lesson.mastery.has("active")) return false
        val saved = Store.readObjCached(desktopStateFile)?.optJSONObject("courses")?.optJSONObject(id)
            ?.optJSONObject("lesson_progress")?.optJSONObject(lesson.moduleId)?.optJSONObject("lessons")
            ?.optJSONObject(lesson.id)?.optJSONObject("mastery") ?: return false
        if (saved.optLong("rev") != lesson.mastery.optLong("rev")) return false
        CourseResumeStore(dataDir, id).check(lesson, text, draftImages.takeIf { it.isNotEmpty() })
    }

    private fun gaokaoObj(root: JSONObject, courseId: String): JSONObject {
        val courses = root.optJSONObject("courses") ?: JSONObject().also { root.put("courses", it) }
        return courses.optJSONObject(courseId) ?: JSONObject().also { courses.put(courseId, it) }
    }

    internal fun classicalReading(): ClassicalReading = ClassicalReading.parse(Store.readObjCached(desktopStateFile)
        ?.optJSONObject("courses")?.optJSONObject("chinese")?.optJSONObject("classical")) ?: ClassicalReading()

    /** 网络请求在锁外完成。若等待期间另一台设备已换篇，则不覆盖新快照。 */
    internal fun saveClassicalReading(reading: ClassicalReading): Boolean = synchronized(lessonLock) {
        val root = Store.readObj(desktopStateFile) ?: if (desktopStateFile.exists()) return false else JSONObject()
        val chinese = gaokaoObj(root, "chinese")
        val previous = ClassicalReading.parse(chinese.optJSONObject("classical"))
        if (reading.updatedMs != (previous?.updatedMs ?: 0L) || reading.items.isEmpty()) return false
        if (previous == reading) return true
        val next = reading.copy(updatedMs = maxOf(System.currentTimeMillis(), reading.updatedMs + 1))
        chinese.put("classical", next.json())
        Store.write(desktopStateFile, root)
    }

    /** 将高考模块大纲与同步课表编译为连续微课轨道（与桌面端算法一致）。 */
    @Synchronized
    fun gaokaoTrack(courseId: String, topic: CourseTopic): GaokaoTrack {
        val root = Store.readObj(desktopStateFile)
        return compileTrack(courseId, topic, root?.optJSONObject("courses")?.optJSONObject(courseId))
    }

    /** 一次读取整科，避免按章节反复解析相同的存档。 */
    @Synchronized
    internal fun courseProfiles(courseId: String, topics: List<CourseTopic>, today: LocalDate): List<Pair<CourseTopic, CourseProfile.Chapter>> {
        val data = Store.readObjCached(desktopStateFile)?.optJSONObject("courses")?.optJSONObject(courseId)
        return topics.map { it to CourseProfile.chapter(compileTrack(courseId, it, data), today) }
    }

    /** 只读一次存档，沿用课程实际的课时编排与状态判定。 */
    @Synchronized
    internal fun planningProgress(courseId: String, topics: List<CourseTopic>): Map<String, AdaptivePlanner.Progress> {
        val data = Store.readObjCached(desktopStateFile)?.optJSONObject("courses")?.optJSONObject(courseId)
        return topics.associate { topic ->
            val track = compileTrack(courseId, topic, data)
            topic.id to AdaptivePlanner.Progress(track.completed, track.total, track.lessons.any { it.status == "in_progress" })
        }
    }

    private fun compileTrack(courseId: String, topic: CourseTopic, gobj: JSONObject?): GaokaoTrack {
        val mid = topic.id
        val memSet = gobj?.optJSONArray("memorized_ids")?.strings()?.toSet().orEmpty()
        val lpRoot = gobj?.optJSONObject("lesson_progress")?.optJSONObject(mid)
        val savedLessons = lpRoot?.optJSONObject("lessons")

        data class RawItem(val id: String, val kind: String, val title: String, val goal: String, val summary: String, val pitfall: String)
        val prerequisites = mutableMapOf<String, List<String>>()
        val ktList = mutableListOf<RawItem>()
        val memList = mutableListOf<RawItem>()

        val catalogArr = gobj?.optJSONObject("lesson_catalog")?.optJSONArray(mid)
        val idxItemsArr = gobj?.optJSONObject("index_items")?.optJSONArray(mid)
        val idxEntriesArr = gobj?.optJSONObject("indexes")?.optJSONObject(mid)?.optJSONArray("entries")
        val rawArr = idxItemsArr ?: idxEntriesArr ?: catalogArr
        if (rawArr != null) {
            for (i in 0 until rawArr.length()) {
                val it = rawArr.optJSONObject(i) ?: continue
                val kind = it.optString("kind", "knowledge").lowercase().let { k ->
                    if (k in listOf("knowledge", "technique", "memory")) k else "knowledge"
                }
                val title = it.optString("title").ifBlank { it.optString("name") }.trim()
                val summary = it.optString("summary").ifBlank { title }.trim()
                if (title.isBlank() && summary.isBlank()) continue
                val id = it.optString("id").ifBlank { "$mid-${kind.first().uppercaseChar()}-${(i + 1).toString().padStart(2, '0')}" }
                val raw = RawItem(id, kind, title.ifBlank { summary.take(32) }, it.optString("goal").trim(), summary, it.optString("pitfall").trim())
                prerequisites[id] = it.optJSONArray("prerequisites")?.strings().orEmpty()
                if (kind == "memory") memList.add(raw) else ktList.add(raw)
            }
        }
        if (memList.isEmpty() && topic.mustMemorize.isNotEmpty()) {
            val memPrefix = when (courseId) {
                "chemistry" -> "mem"
                "biology" -> "bmem"
                "gaokao_english" -> "emem"
                else -> ""
            }
            topic.mustMemorize.forEachIndexed { i, tip ->
                val text = tip.trim()
                if (text.isNotEmpty()) {
                    val cid = if (memPrefix.isNotEmpty()) "${memPrefix}_${mid}_${i + 1}" else "$mid-M-${(i + 1).toString().padStart(2, '0')}"
                    memList.add(RawItem(cid, "memory", "必背要点 ${i + 1}", "", text, ""))
                }
            }
        }
        if (ktList.isEmpty() && memList.isEmpty()) {
            val parts = topic.outline.split('、', '，', '；').map { it.trim() }.filter { it.isNotEmpty() }.take(6)
            if (parts.isEmpty()) {
                ktList.add(RawItem("$mid-K-01", "knowledge", topic.title, "掌握本模块核心概念与方法", topic.outline, topic.teachingFocus))
            } else {
                parts.forEachIndexed { idx, part ->
                    ktList.add(RawItem("$mid-K-${(idx + 1).toString().padStart(2, '0')}", "knowledge", part, "理解并掌握「$part」的核心要点与易错边界", part, topic.teachingFocus))
                }
            }
        }

        val draft = mutableListOf<GaokaoLesson>()
        ktList.forEach { raw ->
            val stRow = savedLessons?.optJSONObject(raw.id)
            val status = stRow?.optString("status", "todo").orEmpty().let { s ->
                if (s in LESSON_STATUS_RANK) s else "todo"
            }
            val goal = raw.goal.ifBlank {
                if (raw.kind == "technique") "识别题型触发信号、熟练拆解模型并规避易错点" else "掌握核心概念边界、适用前提与直觉理解"
            }
            draft.add(GaokaoLesson(
                index = 0, total = 0, id = raw.id, moduleId = mid, kind = raw.kind,
                title = raw.title, goal = goal, summary = raw.summary, pitfall = raw.pitfall,
                memoryIds = emptyList(), status = status, note = stRow?.optString("note").orEmpty(),
                completedAt = stRow?.optString("completed_at").orEmpty(),
                passedBy = stRow?.optString("passed_by").orEmpty(),
                reviewCount = stRow?.optInt("review_count", 0) ?: 0,
            ))
        }
        val chunks = packMemoryChunks(memList)
        chunks.forEachIndexed { ci, chunk ->
            val lid = "$mid-MEM-L${(ci + 1).toString().padStart(2, '0')}"
            val mids = chunk.map { it.id }
            val stRow = savedLessons?.optJSONObject(lid)
            val status = if (stRow != null) {
                stRow.optString("status", "todo").let { s -> if (s in LESSON_STATUS_RANK) s else "todo" }
            } else {
                if (mids.isNotEmpty() && mids.all { it in memSet }) "done" else "todo"
            }
            val title = if (chunks.size == 1) "核心必背与防坑" else "核心必背与防坑（${ci + 1}/${chunks.size}）"
            draft.add(GaokaoLesson(
                index = 0, total = 0, id = lid, moduleId = mid, kind = "memory",
                title = title, goal = "准确复述并辨析本组 ${chunk.size} 条核心必背结论及避坑边界",
                summary = chunk.joinToString("\n") { "- ${it.summary}" },
                pitfall = chunk.firstOrNull()?.pitfall.orEmpty(),
                memoryIds = mids, status = status, note = stRow?.optString("note").orEmpty(),
                completedAt = stRow?.optString("completed_at").orEmpty(),
                passedBy = stRow?.optString("passed_by").orEmpty(),
                reviewCount = stRow?.optInt("review_count", 0) ?: 0,
            ))
        }
        val total = draft.size
        val lessons = draft.mapIndexed { idx, l ->
            l.copy(index = idx + 1, total = total,
                prerequisites = (l.memoryIds.ifEmpty { listOf(l.id) }).flatMap { prerequisites[it].orEmpty() }.distinct(),
                studio = savedLessons?.optJSONObject(l.id)?.optJSONObject("studio") ?: JSONObject(),
                mastery = savedLessons?.optJSONObject(l.id)?.optJSONObject("mastery") ?: JSONObject())
        }
        val completed = lessons.count { it.status == "done" }
        val savedCur = lpRoot?.optString("current_lesson_id").orEmpty()
        val ids = lessons.map { it.id }.toSet()
        val nextId = lessons.firstOrNull { it.status == "in_progress" }?.id
            ?: lessons.firstOrNull { it.status != "done" }?.id
            ?: lessons.lastOrNull()?.id.orEmpty()
        val curId = if (savedCur in ids) savedCur else nextId
        return GaokaoTrack(mid, lessons, completed, total, curId, nextId, total > 0 && completed == total)
    }

    @Synchronized
    fun startGaokaoLesson(courseId: String, moduleId: String, lessonId: String): Boolean = synchronized(lessonLock) {
        if (!isGaokao(courseId) || lessonId.isBlank()) return false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        val lp = gobj.optJSONObject("lesson_progress") ?: JSONObject().also { gobj.put("lesson_progress", it) }
        val mp = lp.optJSONObject(moduleId) ?: JSONObject().also { lp.put(moduleId, it) }
        mp.put("current_lesson_id", lessonId)
        val lmap = mp.optJSONObject("lessons") ?: JSONObject().also { mp.put("lessons", it) }
        val row = lmap.optJSONObject(lessonId) ?: JSONObject().also { lmap.put(lessonId, it) }
        if (row.optString("status") == "done") {
            row.put("review_count", row.optInt("review_count", 0) + 1)
        } else {
            row.put("status", "in_progress")
        }
        row.put("updated_at", LocalDateTime.now().withNano(0).toString())
        return Store.write(desktopStateFile, root)
    }

    @Synchronized
    fun completeGaokaoLesson(
        courseId: String,
        moduleId: String,
        lessonId: String,
        passedBy: String = "manual",
        note: String = "",
        memoryIds: List<String> = emptyList(),
        nextLessonId: String = "",
    ): Boolean = synchronized(lessonLock) {
        if (!isGaokao(courseId) || lessonId.isBlank()) return false
        val now = LocalDateTime.now().withNano(0).toString()
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        val lp = gobj.optJSONObject("lesson_progress") ?: JSONObject().also { gobj.put("lesson_progress", it) }
        val mp = lp.optJSONObject(moduleId) ?: JSONObject().also { lp.put(moduleId, it) }
        val lmap = mp.optJSONObject("lessons") ?: JSONObject().also { mp.put("lessons", it) }
        val row = lmap.optJSONObject(lessonId) ?: JSONObject().also { lmap.put(lessonId, it) }
        row.put("status", "done")
        row.put("passed_by", if (passedBy == "teacher") "teacher" else "manual")
        if (row.optString("completed_at").isBlank()) row.put("completed_at", now)
        if (note.isNotBlank()) {
            row.put("note", note.trim().take(2000))
            CourseSync.stamp(row, "note_rev")
        }
        row.put("updated_at", now)
        if (nextLessonId.isNotBlank()) mp.put("current_lesson_id", nextLessonId)
        if (memoryIds.isNotEmpty()) {
            val cur = gobj.optJSONArray("memorized_ids")?.strings().orEmpty().toMutableSet()
            cur.addAll(memoryIds.filter { it.isNotBlank() })
            gobj.put("memorized_ids", JSONArray(cur.sorted()))
        }
        return Store.write(desktopStateFile, root)
    }

    @Synchronized
    fun resetGaokaoLesson(courseId: String, moduleId: String, lessonId: String): Boolean = synchronized(lessonLock) {
        if (!isGaokao(courseId) || lessonId.isBlank()) return false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        val lp = gobj.optJSONObject("lesson_progress") ?: JSONObject().also { gobj.put("lesson_progress", it) }
        val mp = lp.optJSONObject(moduleId) ?: JSONObject().also { lp.put(moduleId, it) }
        mp.put("current_lesson_id", lessonId)
        val lmap = mp.optJSONObject("lessons") ?: JSONObject().also { mp.put("lessons", it) }
        val row = lmap.optJSONObject(lessonId) ?: JSONObject().also { lmap.put(lessonId, it) }
        row.put("status", "todo")
        CourseSync.stamp(row, "reset_rev")
        row.put("completed_at", "")
        row.put("passed_by", "")
        row.put("updated_at", LocalDateTime.now().withNano(0).toString())
        return Store.write(desktopStateFile, root)
    }

    @Synchronized
    fun saveGaokaoLessonNote(courseId: String, moduleId: String, lessonId: String, note: String, expected: String? = null): Boolean = synchronized(lessonLock) {
        if (!isGaokao(courseId) || lessonId.isBlank()) return false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        val lp = gobj.optJSONObject("lesson_progress") ?: JSONObject().also { gobj.put("lesson_progress", it) }
        val mp = lp.optJSONObject(moduleId) ?: JSONObject().also { lp.put(moduleId, it) }
        val lmap = mp.optJSONObject("lessons") ?: JSONObject().also { mp.put("lessons", it) }
        val row = lmap.optJSONObject(lessonId) ?: JSONObject().also { lmap.put(lessonId, it) }
        if (expected != null && row.optString("note") != expected) return false
        row.put("note", note.trim().take(2000))
        CourseSync.stamp(row, "note_rev")
        row.put("updated_at", LocalDateTime.now().withNano(0).toString())
        return Store.write(desktopStateFile, root)
    }

    /** 网络请求不持锁，写入时重读并核对版本，拒绝重复提交和过期回包。 */
    fun saveMastery(courseId: String, lesson: GaokaoLesson, next: JSONObject): Boolean =
        saveActivity(courseId, lesson, next, "mastery", lesson.mastery)

    fun saveStudio(courseId: String, lesson: GaokaoLesson, next: JSONObject): Boolean =
        saveActivity(courseId, lesson, next, "studio", lesson.studio)

    @Synchronized
    private fun saveActivity(courseId: String, lesson: GaokaoLesson, next: JSONObject, field: String, before: JSONObject): Boolean = synchronized(lessonLock) {
        require(isGaokao(courseId) && lesson.id.isNotBlank())
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        val lp = gobj.optJSONObject("lesson_progress") ?: JSONObject().also { gobj.put("lesson_progress", it) }
        val mp = lp.optJSONObject(lesson.moduleId) ?: JSONObject().also { lp.put(lesson.moduleId, it) }
        val lessons = mp.optJSONObject("lessons") ?: JSONObject().also { mp.put("lessons", it) }
        val row = lessons.optJSONObject(lesson.id) ?: JSONObject().put("status", lesson.status).also { lessons.put(lesson.id, it) }
        val rev = row.optJSONObject(field)?.optLong("rev") ?: 0L
        check(rev == before.optLong("rev")) { "课时进度已变化，请刷新后重试" }
        if (field == "studio") {
            val mastery = row.optJSONObject("mastery")
            check(mastery?.has("active") != true && (mastery?.optLong("rev") ?: 0L) == lesson.mastery.optLong("rev")) {
                "检验已变化，请刷新后重试"
            }
        }
        row.put(field, JSONObject(next.toString()).put("rev", maxOf(System.currentTimeMillis(), rev + 1)))
        if (!Store.write(desktopStateFile, root)) return false
        field != "mastery" || CourseResumeStore(dataDir, courseId).check(lesson.copy(mastery = row.getJSONObject(field)))
    }

    fun stateLastModified(): Long = maxOf(desktopStateFile.lastModified(),
        GAOKAO_IDS.maxOf { CourseResumeStore(dataDir, it).modified() })

    @Synchronized
    fun gaokaoTargets(courseId: String, moduleId: String): Triple<Boolean, Int, Int> {
        val root = Store.readObjCached(desktopStateFile)
        val gobj = root?.optJSONObject("courses")?.optJSONObject(courseId) ?: return Triple(false, 25, 20)
        val basic = gobj.optBoolean("basic_mode", false)
        val mt = gobj.optJSONObject("module_targets")?.optJSONObject(moduleId)
        val diff = (mt?.optInt("difficulty_target", gobj.optInt("difficulty_target", 25))
            ?: gobj.optInt("difficulty_target", 25)).coerceIn(0, 100)
        val nov = (mt?.optInt("novelty_target", gobj.optInt("novelty_target", 20))
            ?: gobj.optInt("novelty_target", 20)).coerceIn(0, 100)
        return Triple(basic, diff, nov)
    }

    fun setGaokaoSelectedModule(courseId: String, moduleId: String): Boolean = synchronized(lessonLock) {
        val mid = moduleId.trim().uppercase()
        if (!isGaokao(courseId) || mid.isEmpty()) return@synchronized false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        when (courseId) {
            "oep" -> (gobj.optJSONObject("selected_modules") ?: JSONObject().also { gobj.put("selected_modules", it) }).put("oep", mid)
            "physics", "chinese" -> gobj.put("selected_module", mid)
            else -> gobj.put("active_module_id", mid)
        }
        CourseSync.touchSettingMt(gobj, "selected_module")
        Store.write(desktopStateFile, root)
    }

    fun setGaokaoBasicMode(courseId: String, enabled: Boolean): Boolean = synchronized(lessonLock) {
        if (!isGaokao(courseId)) return@synchronized false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        gobj.put("basic_mode", enabled)
        CourseSync.touchSettingMt(gobj, "basic_mode")
        Store.write(desktopStateFile, root)
    }

    fun setGaokaoModuleTargets(courseId: String, moduleId: String, difficulty: Int, novelty: Int): Boolean = synchronized(lessonLock) {
        if (!isGaokao(courseId)) return@synchronized false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val gobj = gaokaoObj(root, courseId)
        val d = difficulty.coerceIn(0, 100)
        val n = novelty.coerceIn(0, 100)
        if (moduleId.isNotBlank()) {
            val mts = gobj.optJSONObject("module_targets") ?: JSONObject().also { gobj.put("module_targets", it) }
            mts.put(moduleId, JSONObject().put("difficulty_target", d).put("novelty_target", n))
            CourseSync.touchSettingMt(gobj, "mt:$moduleId")
        } else {
            gobj.put("difficulty_target", d)
            gobj.put("novelty_target", n)
            CourseSync.touchSettingMt(gobj, "difficulty_target")
            CourseSync.touchSettingMt(gobj, "novelty_target")
        }
        Store.write(desktopStateFile, root)
    }

    fun learningMaterials(course: String): List<JSONObject> = synchronized(lessonLock) {
        CourseSync.materials(Store.readObjCached(desktopStateFile) ?: JSONObject(), course)
    }

    fun reviewMaterial(course: String, id: String, revision: String, hit: Boolean, day: LocalDate = LocalDate.now()): Boolean =
        synchronized(lessonLock) {
            val root = Store.readObj(desktopStateFile) ?: return false
            CourseSync.review(root, course, id, revision, hit, day) && Store.write(desktopStateFile, root)
        }

    private fun jsonEqual(a: Any?, b: Any?): Boolean = when {
        a === b -> true
        a == null || a === JSONObject.NULL -> b == null || b === JSONObject.NULL
        a is JSONObject && b is JSONObject -> {
            val ka = a.keys().asSequence().toSet()
            val kb = b.keys().asSequence().toSet()
            ka == kb && ka.all { jsonEqual(a.opt(it), b.opt(it)) }
        }
        a is JSONArray && b is JSONArray -> {
            a.length() == b.length() && (0 until a.length()).all { jsonEqual(a.opt(it), b.opt(it)) }
        }
        a is Number && b is Number -> a.toDouble() == b.toDouble()
        else -> a == b
    }

    /** 读取顶层 competency 节点快照。 */
    @Synchronized
    fun competency(): JSONObject = synchronized(lessonLock) {
        val raw = Store.readObjCached(desktopStateFile)?.optJSONObject("competency")
        val copy = if (raw != null) JSONObject(raw.toString()) else JSONObject()
        CompetencyEvidence.ensureComp(copy)
    }

    /** 原子保存顶层 competency 节点，保留 course_state.json 其余字段。 */
    @Synchronized
    fun saveCompetency(comp: JSONObject): Boolean = synchronized(lessonLock) {
        val root = Store.readObj(desktopStateFile) ?: if (desktopStateFile.exists()) return false else JSONObject()
        val copy = CompetencyEvidence.ensureComp(JSONObject(comp.toString()))
        root.put("competency", copy)
        Store.write(desktopStateFile, root)
    }

    /** 写入或更新一条能力证据（按 id 去重，高 rev 胜出），并标记受影响报告。 */
    @Synchronized
    fun upsertCompetencyEvidence(item: JSONObject): Pair<Boolean, List<String>> = synchronized(lessonLock) {
        val root = Store.readObj(desktopStateFile) ?: if (desktopStateFile.exists()) return false to emptyList() else JSONObject()
        val comp = CompetencyEvidence.ensureComp(root.optJSONObject("competency") ?: JSONObject().also { root.put("competency", it) })
        val (updated, stale) = CompetencyEvidence.upsertEvidence(comp, item)
        if (!updated && stale.isEmpty()) return false to emptyList()
        if (!Store.write(desktopStateFile, root)) return false to emptyList()
        updated to stale
    }

    /** 对已有证据改判或作废，保留 original_* 并递增 rev。 */
    @Synchronized
    fun regradeCompetencyEvidence(
        evidenceId: String,
        passed: Boolean? = null,
        cause: String? = null,
        evidenceText: String? = null,
        voided: Boolean? = null,
    ): JSONObject? = synchronized(lessonLock) {
        val root = Store.readObj(desktopStateFile) ?: return null
        val comp = CompetencyEvidence.ensureComp(root.optJSONObject("competency") ?: JSONObject().also { root.put("competency", it) })
        val updated = CompetencyEvidence.regradeEvidence(comp, evidenceId, passed, cause, evidenceText, voided) ?: return null
        if (!Store.write(desktopStateFile, root)) return null
        JSONObject(updated.toString())
    }

    /** 保存学科能力框架（按版本号合并）。 */
    @Synchronized
    fun saveCompetencyFramework(courseId: String, fw: JSONObject): Boolean = synchronized(lessonLock) {
        if (courseId.isBlank()) return false
        val root = Store.readObj(desktopStateFile) ?: if (desktopStateFile.exists()) return false else JSONObject()
        val comp = CompetencyEvidence.ensureComp(root.optJSONObject("competency") ?: JSONObject().also { root.put("competency", it) })
        val fws = comp.getJSONObject("frameworks")
        val merged = CompetencyEvidence.mergeFramework(fws.optJSONObject(courseId), fw)
        fws.put(courseId, merged)
        Store.write(desktopStateFile, root)
    }

    /** 保存训练会话（按 updated_at 与集合并集合并）。 */
    @Synchronized
    fun saveTrainingSession(session: JSONObject): Boolean = synchronized(lessonLock) {
        val sid = session.optString("id").trim()
        if (sid.isEmpty()) return false
        val root = Store.readObj(desktopStateFile) ?: if (desktopStateFile.exists()) return false else JSONObject()
        val comp = CompetencyEvidence.ensureComp(root.optJSONObject("competency") ?: JSONObject().also { root.put("competency", it) })
        val sessions = comp.getJSONObject("sessions")
        val incoming = JSONObject().put(sid, JSONObject(session.toString()))
        comp.put("sessions", CompetencyEvidence.mergeSessionsMap(sessions, incoming))
        Store.write(desktopStateFile, root)
    }

    /** 保存学习报告（按最新 created_at 与 stale_by_regrade 单调 OR 合并）。 */
    @Synchronized
    fun saveLearningReport(report: JSONObject): Boolean = synchronized(lessonLock) {
        val rid = report.optString("id").trim()
        if (rid.isEmpty()) return false
        val root = Store.readObj(desktopStateFile) ?: if (desktopStateFile.exists()) return false else JSONObject()
        val comp = CompetencyEvidence.ensureComp(root.optJSONObject("competency") ?: JSONObject().also { root.put("competency", it) })
        val reports = comp.getJSONObject("reports")
        val incoming = JSONObject().put(rid, JSONObject(report.toString()))
        comp.put("reports", CompetencyEvidence.mergeReportsMap(reports, incoming))
        CompetencyEvidence.markStaleReports(comp)
        Store.write(desktopStateFile, root)
    }

    /** 导出与桌面端 CourseStore.sync_doc() 同构的跨设备同步文档。 */
    fun syncDoc(): Map<String, Any?> = synchronized(lessonLock) {
        val out = LinkedHashMap<String, Any?>()
        val root = Store.readObj(desktopStateFile)
        if (root != null) CourseSync.export(root).takeIf { it.length() > 0 }?.let { out["prog:learning"] = it }
        val adaptiveTs = root?.optLong("adaptive_teaching_updated_at", 0L) ?: 0L
        val adaptiveOn = if (root != null && root.has("adaptive_teaching")) root.optBoolean("adaptive_teaching", true) else true
        out["meta"] = JSONObject()
            .put("active_course", activeCourse())
            .put("enabled_courses", JSONArray(CourseCatalog.courses().map { it.id }.filter { it in enabledCourses() }))
            .put("adaptive_teaching", adaptiveOn)
            .put("adaptive_teaching_updated_at", adaptiveTs)
        val courses = root?.optJSONObject("courses") ?: JSONObject()
        root?.optJSONObject("stage0_trials")?.let { trials ->
            val normalized = JSONObject()
            trials.keys().forEach { cid -> normalized.put(cid, normalizedStage0Tasks(trials.optJSONObject(cid))) }
            out["stage0_trials"] = normalized
        }
        root?.optJSONObject("unit_practice_logs")?.let { rawLogs ->
            val outLogs = JSONObject()
            rawLogs.keys().forEach { cid ->
                if (cid !in listOf("music", "literature", "english")) return@forEach
                val units = rawLogs.optJSONObject(cid) ?: return@forEach
                val outUnits = JSONObject()
                units.keys().forEach { uid ->
                    val rows = units.optJSONArray(uid)?.objects().orEmpty()
                        .map { normalizePracticeLog(cid, uid, it) }
                        .sortedBy { parseStage0Instant(it.optString("created_at")) ?: Instant.EPOCH }
                        .takeLast(60)
                    outUnits.put(uid, JSONArray().apply { rows.forEach { put(it) } })
                }
                outLogs.put(cid, outUnits)
            }
            if (outLogs.length() > 0) out["unit_practice_logs"] = outLogs
        }
        for (cid in listOf("music", "literature", "english")) {
            val cobj = courses.optJSONObject(cid) ?: continue
            val tracksOut = JSONObject()
            val tracks = cobj.optJSONObject("tracks")
            tracks?.keys()?.forEach { tname ->
                val ts = tracks.optJSONObject(tname) ?: return@forEach
                tracksOut.put(tname, JSONObject()
                    .put("unlocked_units", ts.optJSONArray("unlocked_units") ?: JSONArray().put("0.1"))
                    .put("exams_passed", JSONArray(ts.passedExamStages().sorted()))
                    .put("exam_passed", ts.optBoolean("exam_passed", false))
                    .put("unit_best_scores", ts.optJSONObject("unit_best_scores") ?: JSONObject())
                    .put("last_practiced_at", ts.optString("last_practiced_at")))
            }
            val prog = JSONObject()
                // 同步文档保留真实阶段；试用期只限制界面与入口，结束试用后可恢复历史进度。
                .put("stage", cobj.optInt("stage", 0).coerceIn(0, 4))
                .put("tracks", tracksOut)
            if (cid == "literature") prog.put("preferred_genre", cobj.optString("preferred_genre", "free"))
            if (cid == "english") {
                val pl = cobj.optJSONObject("placement")
                prog.put("placement_done", pl?.optBoolean("done", false) ?: cobj.optBoolean("placement_done", false))
                prog.put("placement_stage", (pl?.optInt("stage", 0) ?: cobj.optInt("placement_stage", 0)).coerceIn(0, 4))
                val di = cobj.optJSONObject("done_items")
                if (di != null) {
                    val dd = di.optJSONArray("drill")?.strings().orEmpty().takeLast(400)
                    val dw = di.optJSONArray("writing")?.strings().orEmpty().takeLast(400)
                    prog.put("done_drill_ids", JSONArray(dd))
                    prog.put("done_writing_ids", JSONArray(dw))
                }
            }
            out["prog:$cid"] = prog
            val sesList = cobj.optJSONArray("sessions")?.objects().orEmpty().takeLast(30)
            for (s in sesList) {
                val sid = s.optString("id")
                if (sid.isBlank()) continue
                val copy = JSONObject(s.toString())
                copy.optJSONObject("meta")?.let { m ->
                    listOf("excerpt", "draft", "review", "source_excerpt").forEach { m.remove(it) }
                }
                out["ses:$cid:$sid"] = copy
            }
            val repList = cobj.optJSONArray("reports")?.objects().orEmpty().takeLast(15)
            for (r in repList) {
                val rid = r.optString("id")
                if (rid.isBlank()) continue
                out["rep:$cid:$rid"] = JSONObject()
                    .put("id", rid)
                    .put("date", r.optString("date"))
                    .put("ts", r.optString("ts"))
                    .put("course", cid)
                    .put("session_ids", r.optJSONArray("session_ids") ?: JSONArray())
                    .put("overall_score", r.optDouble("overall_score", 0.0))
                    .put("overall_grade", r.optString("overall_grade", "fail"))
                    .put("hard_gate_failed", r.optJSONArray("hard_gate_failed") ?: JSONArray())
                    .put("highlights", r.optJSONArray("highlights") ?: JSONArray())
                    .put("top_weakness", r.optString("top_weakness"))
                    .put("summary_text", r.optString("summary_text"))
                    .put("persona", r.optString("persona"))
                    .put("inspection_reply", r.optString("inspection_reply"))
                    .put("inspection_at", r.optString("inspection_at"))
            }
        }
        for (gid in listOf("oep", "physics", "chinese", "chemistry", "biology", "gaokao_english")) {
            val checkpoint = CourseResumeStore(dataDir, gid).read()
            val gobj = courses.optJSONObject(gid)
            if (gobj == null) {
                if (checkpoint != null) out["gaokao:$gid"] = JSONObject().put("resume", checkpoint.json())
                continue
            }
            val sel = when (gid) {
                "oep" -> gobj.optJSONObject("selected_modules")?.optString("oep").orEmpty().ifBlank { gobj.optString("active_module_id") }
                "physics", "chinese" -> gobj.optString("selected_module").ifBlank { gobj.optString("active_module_id") }
                else -> gobj.optString("active_module_id").ifBlank { gobj.optString("selected_module") }
            }
            val progress = gobj.optJSONObject("lesson_progress") ?: JSONObject()
            for (mid in progress.keys()) {
                val lessons = progress.optJSONObject(mid)?.optJSONObject("lessons") ?: continue
                for (lid in lessons.keys()) CourseMastery.compactEvidence(lessons.optJSONObject(lid)?.optJSONObject("mastery"))
            }
            val wbSrc = gobj.optJSONArray("wrong_book") ?: JSONArray()
            val wbExport = JSONArray()
            val wbStart = maxOf(0, wbSrc.length() - 120)
            for (i in wbStart until wbSrc.length()) wbSrc.optJSONObject(i)?.let { wbExport.put(JSONObject(it.toString())) }
            out["gaokao:$gid"] = JSONObject()
                .put("selected_module", sel)
                .put("basic_mode", gobj.optBoolean("basic_mode", false))
                .put("difficulty_target", gobj.optInt("difficulty_target", 25))
                .put("novelty_target", gobj.optInt("novelty_target", 20))
                .put("memorized_ids", gobj.optJSONArray("memorized_ids") ?: JSONArray())
                .put("module_targets", gobj.optJSONObject("module_targets") ?: JSONObject())
                .put("settings_mt", gobj.optJSONObject("settings_mt") ?: JSONObject())
                .put("wrong_book", wbExport)
                .put("wrong_resets", gobj.optJSONObject("wrong_resets") ?: JSONObject())
                .put("lesson_progress", progress)
                .put("lesson_catalog", gobj.optJSONObject("lesson_catalog") ?: JSONObject())
                .apply {
                    if (checkpoint != null) put("resume", checkpoint.json())
                    if (gid == "chinese") ClassicalReading.parse(gobj.optJSONObject("classical"))?.let {
                        put("classical", it.json())
                    }
                }
        }
        val compRaw = root?.optJSONObject("competency")
        if (compRaw != null) {
            val comp = CompetencyEvidence.ensureComp(JSONObject(compRaw.toString()))
            val fws = comp.getJSONObject("frameworks")
            fws.keys().forEach { cid ->
                fws.optJSONObject(cid)?.let { out["comp:fw:$cid"] = JSONObject(it.toString()) }
            }
            fun emitCompMap(prefix: String, src: JSONObject) {
                val grouped = linkedMapOf<String, JSONObject>()
                src.keys().forEach { id ->
                    val obj = src.optJSONObject(id) ?: return@forEach
                    val cid = obj.optString("course_id").trim().ifEmpty { "unknown" }
                    grouped.getOrPut(cid) { JSONObject() }.put(id, JSONObject(obj.toString()))
                }
                grouped.forEach { (cid, map) -> out["$prefix:$cid"] = map }
            }
            emitCompMap("comp:ev", comp.getJSONObject("evidence"))
            emitCompMap("comp:ses", comp.getJSONObject("sessions"))
            emitCompMap("comp:rep", comp.getJSONObject("reports"))
        }
        out
    }

    /** 将远端同步来的 course 文档单调合并到本地 course_state.json。 */
    fun applySyncDoc(changes: Map<String, Any?>): Boolean = synchronized(lessonLock) {
        if (changes.isEmpty()) return false
        val root = Store.readObj(desktopStateFile) ?: JSONObject()
        val courses = root.optJSONObject("courses") ?: JSONObject().also { root.put("courses", it) }
        val gradeRank = mapOf("fail" to 0, "pass" to 1, "excellent" to 2)
        var changed = false
        for ((key, rawVal) in changes) {
            val value = rawVal as? JSONObject ?: continue
            when {
                key == "stage0_trials" -> {
                    val localTrials = root.optJSONObject("stage0_trials") ?: JSONObject().also { root.put("stage0_trials", it) }
                    value.keys().forEach { cid ->
                        if (cid !in setOf("music", "literature", "english")) return@forEach
                        val incoming = value.optJSONObject(cid) ?: return@forEach
                        val local = localTrials.optJSONObject(cid) ?: JSONObject().also { localTrials.put(cid, it) }
                        incoming.keys().forEach { taskId ->
                            val row = incoming.optJSONObject(taskId) ?: return@forEach
                            val old = local.optJSONObject(taskId)
                            val merged = mergeStage0Trial(row, old)
                            // 旧档存在嵌套就直接替换，避免为比较再次序列化整棵历史树。
                            if (old == null || old.optJSONArray("history")?.objects()?.any { it.has("history") } == true ||
                                merged.toString() != old.toString()) {
                                local.put(taskId, merged)
                                changed = true
                            }
                        }
                    }
                }
                key == "unit_practice_logs" -> {
                    val localRoot = root.optJSONObject("unit_practice_logs") ?: JSONObject().also { root.put("unit_practice_logs", it) }
                    value.keys().forEach { cid ->
                        if (cid !in listOf("music", "literature", "english")) return@forEach
                        val units = value.optJSONObject(cid) ?: return@forEach
                        val localC = localRoot.optJSONObject(cid) ?: JSONObject().also { localRoot.put(cid, it) }
                        units.keys().forEach { uid ->
                            val arr = localC.optJSONArray(uid) ?: JSONArray()
                            val byId = LinkedHashMap<String, JSONObject>()
                            for (i in 0 until arr.length()) {
                                val raw = arr.optJSONObject(i) ?: continue
                                val norm = normalizePracticeLog(cid, uid, raw)
                                val id = norm.optString("id")
                                if (id.isNotBlank() && !byId.containsKey(id)) byId[id] = norm
                            }
                            units.optJSONArray(uid)?.objects().orEmpty().forEach { raw ->
                                val norm = normalizePracticeLog(cid, uid, raw)
                                val id = norm.optString("id")
                                if (id.isNotBlank() && !byId.containsKey(id)) byId[id] = norm
                            }
                            val rows = byId.values
                                .sortedBy { parseStage0Instant(it.optString("created_at")) ?: Instant.EPOCH }
                                .takeLast(60)
                            val mergedArr = JSONArray().apply { rows.forEach { put(it) } }
                            if (mergedArr.toString() != arr.toString()) {
                                localC.put(uid, mergedArr)
                                changed = true
                            }
                        }
                    }
                }
                key == "meta" -> {
                    val en = value.optJSONArray("enabled_courses")?.strings()?.filter { CourseCatalog.course(it) != null }.orEmpty()
                    if (en.isNotEmpty()) {
                        root.put("enabled_courses", JSONArray(en))
                        changed = true
                    }
                    val ac = value.optString("active_course")
                    if (ac.isNotBlank() && CourseCatalog.course(ac) != null) {
                        root.put("active_course", ac)
                        changed = true
                    }
                    if (value.has("adaptive_teaching")) {
                        val rTs = value.optLong("adaptive_teaching_updated_at", 0L).coerceAtLeast(0L)
                        val lTs = root.optLong("adaptive_teaching_updated_at", 0L).coerceAtLeast(0L)
                        if (rTs > lTs) {
                            root.put("adaptive_teaching", value.optBoolean("adaptive_teaching", true))
                            root.put("adaptive_teaching_updated_at", rTs)
                            changed = true
                        }
                    }
                }
                key == "prog:learning" -> if (CourseSync.merge(root, value)) changed = true
                key.startsWith("prog:") -> {
                    val cid = key.removePrefix("prog:")
                    if (cid !in listOf("music", "literature", "english")) continue
                    val cobj = courses.optJSONObject(cid) ?: JSONObject().also { courses.put(cid, it) }
                    val rStage = value.optInt("stage", 0).coerceIn(0, 4)
                    if (rStage > cobj.optInt("stage", 0)) {
                        cobj.put("stage", rStage)
                        changed = true
                    }
                    if (cid == "literature" && value.optString("preferred_genre").isNotBlank()) {
                        cobj.put("preferred_genre", value.optString("preferred_genre"))
                        changed = true
                    } else if (cid == "english") {
                        val rPl = value.optJSONObject("placement")
                        val rDone = value.optBoolean("placement_done", rPl?.optBoolean("done", false) ?: false)
                        val rPlStage = maxOf(value.optInt("placement_stage", 0), rPl?.optInt("stage", 0) ?: 0).coerceIn(0, 4)
                        if (rDone) {
                            val pl = cobj.optJSONObject("placement") ?: JSONObject().also { cobj.put("placement", it) }
                            val prevDone = pl.optBoolean("done", cobj.optBoolean("placement_done", false))
                            val prevStage = maxOf(pl.optInt("stage", 0), cobj.optInt("placement_stage", 0))
                            val nextStage = maxOf(prevStage, rPlStage)
                            if (!prevDone || nextStage > prevStage) {
                                pl.put("done", true).put("stage", nextStage)
                                cobj.put("placement_done", true).put("placement_stage", nextStage)
                                changed = true
                            }
                        }
                        val di = cobj.optJSONObject("done_items") ?: JSONObject().also { cobj.put("done_items", it) }
                        listOf("drill" to "done_drill_ids", "writing" to "done_writing_ids").forEach { (tname, syncKey) ->
                            val rem = value.optJSONArray(syncKey) ?: return@forEach
                            val cur = di.optJSONArray(tname)?.strings().orEmpty().filter { it.isNotBlank() }.toMutableList()
                            val seen = cur.toMutableSet()
                            var added = false
                            for (rid in rem.strings()) {
                                val clean = rid.trim()
                                if (clean.isNotEmpty() && seen.add(clean)) {
                                    cur.add(clean)
                                    added = true
                                }
                            }
                            if (added) {
                                di.put(tname, JSONArray(cur.takeLast(400)))
                                changed = true
                            }
                        }
                    }
                    val lTracks = cobj.optJSONObject("tracks") ?: JSONObject().also { cobj.put("tracks", it) }
                    val rTracks = value.optJSONObject("tracks") ?: JSONObject()
                    rTracks.keys().forEach { tname ->
                        val rt = rTracks.optJSONObject(tname) ?: return@forEach
                        val lt = lTracks.optJSONObject(tname) ?: JSONObject().also { lTracks.put(tname, it) }
                        val curU = (lt.optJSONArray("unlocked_units")?.strings().orEmpty().ifEmpty { listOf("0.1") }).toMutableList()
                        for (u in rt.optJSONArray("unlocked_units")?.strings().orEmpty()) {
                            if (u.isNotBlank() && u !in curU) { curU.add(u); changed = true }
                        }
                        lt.put("unlocked_units", JSONArray(curU))
                        val curEp = lt.passedExamStages()
                        val mergedEp = curEp + rt.passedExamStages()
                        if (mergedEp != curEp || (!lt.has("exams_passed") && curEp.isNotEmpty())) changed = true
                        lt.put("exams_passed", JSONArray(mergedEp.sorted()))
                        if (rt.optBoolean("exam_passed", false) && !lt.optBoolean("exam_passed", false)) {
                            lt.put("exam_passed", true)
                            changed = true
                        }
                        val lBest = lt.optJSONObject("unit_best_scores") ?: JSONObject().also { lt.put("unit_best_scores", it) }
                        val rBest = rt.optJSONObject("unit_best_scores") ?: JSONObject()
                        rBest.keys().forEach { u ->
                            val rb = rBest.optJSONObject(u) ?: return@forEach
                            val lb = lBest.optJSONObject(u)
                            val rr = gradeRank[rb.optString("grade")] ?: 0
                            val lr = if (lb != null) (gradeRank[lb.optString("grade")] ?: 0) else -1
                            val rs = rb.optDouble("score", 0.0)
                            val ls = lb?.optDouble("score", -1.0) ?: -1.0
                            if (rr > lr || (rr == lr && rs > ls)) {
                                lBest.put(u, JSONObject(rb.toString()))
                                changed = true
                            }
                        }
                        val rLp = rt.optString("last_practiced_at")
                        if (rLp > lt.optString("last_practiced_at")) {
                            lt.put("last_practiced_at", rLp)
                            changed = true
                        }
                    }
                }
                key.startsWith("ses:") -> {
                    val parts = key.split(":", limit = 3)
                    if (parts.size != 3) continue
                    val cid = parts[1]; val sid = parts[2]
                    if (cid !in listOf("music", "literature", "english")) continue
                    val cobj = courses.optJSONObject(cid) ?: JSONObject().also { courses.put(cid, it) }
                    val list = cobj.optJSONArray("sessions") ?: JSONArray().also { cobj.put("sessions", it) }
                    if (list.objects().none { it.optString("id") == sid }) {
                        val row = JSONObject(value.toString()).apply { if (optString("id").isBlank()) put("id", sid) }
                        list.put(row)
                        while (list.length() > 400) list.remove(0)
                        changed = true
                    }
                }
                key.startsWith("rep:") -> {
                    val parts = key.split(":", limit = 3)
                    if (parts.size != 3) continue
                    val cid = parts[1]; val rid = parts[2]
                    if (cid !in listOf("music", "literature", "english")) continue
                    val cobj = courses.optJSONObject(cid) ?: JSONObject().also { courses.put(cid, it) }
                    val list = cobj.optJSONArray("reports") ?: JSONArray().also { cobj.put("reports", it) }
                    val existing = list.objects().firstOrNull { it.optString("id") == rid }
                    if (existing == null) {
                        val row = JSONObject(value.toString()).apply { if (optString("id").isBlank()) put("id", rid) }
                        list.put(row)
                        while (list.length() > 180) list.remove(0)
                        changed = true
                    } else if (value.optString("inspection_reply").isNotBlank() && existing.optString("inspection_reply").isBlank()) {
                        existing.put("inspection_reply", value.optString("inspection_reply"))
                        existing.put("persona", value.optString("persona"))
                        existing.put("inspection_at", value.optString("inspection_at"))
                        changed = true
                    }
                }
                key.startsWith("gaokao:") -> {
                    val gid = key.removePrefix("gaokao:")
                    if (gid !in listOf("oep", "physics", "chinese", "chemistry", "biology", "gaokao_english")) continue
                    val gobj = courses.optJSONObject(gid) ?: JSONObject().also { courses.put(gid, it) }
                    if (CourseResumeStore(dataDir, gid).merge(value.optJSONObject("resume"))) changed = true
                    if (gid == "chinese") ClassicalReading.parse(value.optJSONObject("classical"))?.let { incoming ->
                        val current = ClassicalReading.parse(gobj.optJSONObject("classical"))
                        val merged = current?.merge(incoming) ?: incoming
                        if (merged != current) {
                            gobj.put("classical", merged.json())
                            changed = true
                        }
                    }
                    val locMts = gobj.optJSONObject("settings_mt") ?: JSONObject().also { gobj.put("settings_mt", it) }
                    val remMts = value.optJSONObject("settings_mt") ?: JSONObject()
                    fun acceptSetting(mtKey: String, hasLocal: Boolean): Boolean {
                        val rTs = remMts.optLong(mtKey, 0L)
                        val lTs = locMts.optLong(mtKey, 0L)
                        if (rTs > lTs) { locMts.put(mtKey, rTs); return true }
                        if (rTs == 0L && lTs == 0L && !hasLocal) return true
                        return false
                    }
                    val sel = value.optString("selected_module")
                    if (sel.isNotBlank()) {
                        when (gid) {
                            "oep" -> {
                                val sm = gobj.optJSONObject("selected_modules") ?: JSONObject().also { gobj.put("selected_modules", it) }
                                if (sm.optString("oep") != sel && acceptSetting("selected_module", sm.optString("oep").isNotBlank())) {
                                    sm.put("oep", sel); changed = true
                                }
                            }
                            "physics", "chinese" -> {
                                if (gobj.optString("selected_module") != sel && acceptSetting("selected_module", gobj.optString("selected_module").isNotBlank())) {
                                    gobj.put("selected_module", sel); changed = true
                                }
                            }
                            else -> {
                                if (gobj.optString("active_module_id") != sel && acceptSetting("selected_module", gobj.optString("active_module_id").isNotBlank())) {
                                    gobj.put("active_module_id", sel); changed = true
                                }
                            }
                        }
                    }
                    if (value.has("basic_mode")) {
                        val b = value.optBoolean("basic_mode")
                        if ((!gobj.has("basic_mode") || gobj.optBoolean("basic_mode") != b) && acceptSetting("basic_mode", gobj.has("basic_mode"))) {
                            gobj.put("basic_mode", b)
                            changed = true
                        }
                    }
                    if (value.has("difficulty_target")) {
                        val d = value.optInt("difficulty_target", 25).coerceIn(0, 100)
                        if ((!gobj.has("difficulty_target") || gobj.optInt("difficulty_target") != d) && acceptSetting("difficulty_target", gobj.has("difficulty_target"))) {
                            gobj.put("difficulty_target", d)
                            changed = true
                        }
                    }
                    if (value.has("novelty_target")) {
                        val n = value.optInt("novelty_target", 20).coerceIn(0, 100)
                        if ((!gobj.has("novelty_target") || gobj.optInt("novelty_target") != n) && acceptSetting("novelty_target", gobj.has("novelty_target"))) {
                            gobj.put("novelty_target", n)
                            changed = true
                        }
                    }
                    val remMem = value.optJSONArray("memorized_ids")?.strings().orEmpty().filter { it.isNotBlank() }.toSet()
                    if (remMem.isNotEmpty()) {
                        val curMem = gobj.optJSONArray("memorized_ids")?.strings().orEmpty().filter { it.isNotBlank() }.toSet()
                        if ((remMem - curMem).isNotEmpty()) {
                            gobj.put("memorized_ids", JSONArray((curMem + remMem).sorted()))
                            changed = true
                        }
                    }
                    value.optJSONObject("module_targets")?.let { mt ->
                        val dst = gobj.optJSONObject("module_targets") ?: JSONObject().also { gobj.put("module_targets", it) }
                        mt.keys().forEach { mk ->
                            val mv = mt.optJSONObject(mk) ?: return@forEach
                            val norm = JSONObject(mv.toString())
                            for (axis in listOf("difficulty_target", "novelty_target", "difficulty", "novelty")) {
                                if (norm.has(axis)) norm.put(axis, norm.optInt(axis).coerceIn(0, 100))
                            }
                            if (dst.optJSONObject(mk)?.toString() != norm.toString() && acceptSetting("mt:$mk", dst.has(mk))) {
                                dst.put(mk, norm)
                                changed = true
                            }
                        }
                    }
                    val incomingResets = value.optJSONObject("wrong_resets")
                    val rwb = value.optJSONArray("wrong_book")
                    if (rwb != null || incomingResets != null) {
                        val resets = gobj.optJSONObject("wrong_resets") ?: JSONObject()
                        incomingResets?.keys()?.forEach { eid ->
                            val rev = incomingResets.opt(eid) as? String ?: return@forEach
                            if (eid.isNotEmpty() && rev > resets.optString(eid)) {
                                resets.put(eid, rev)
                                gobj.put("wrong_resets", resets)
                                changed = true
                            }
                        }
                        val (mergedWb, wbChanged) = CourseSync.mergeWrongBook(
                            gobj.optJSONArray("wrong_book"), rwb ?: JSONArray(), resets = resets,
                        )
                        if (wbChanged) {
                            gobj.put("wrong_book", mergedWb)
                            changed = true
                        }
                    }
                    value.optJSONObject("lesson_catalog")?.let { cat ->
                        val dstCat = gobj.optJSONObject("lesson_catalog") ?: JSONObject().also { gobj.put("lesson_catalog", it) }
                        cat.keys().forEach { cmid ->
                            cat.optJSONArray(cmid)?.let { arr ->
                                // 与桌面端一致：仅在本地缺少该模块目录时填入，不覆盖已有目录。
                                if (arr.length() > 0 && (dstCat.optJSONArray(cmid)?.length() ?: 0) == 0) {
                                    dstCat.put(cmid, JSONArray(arr.toString()))
                                    changed = true
                                }
                            }
                        }
                    }
                    value.optJSONObject("lesson_progress")?.let { rlp ->
                        val dstLp = gobj.optJSONObject("lesson_progress") ?: JSONObject().also { gobj.put("lesson_progress", it) }
                        rlp.keys().forEach { lmid ->
                            val rmp = rlp.optJSONObject(lmid) ?: return@forEach
                            val lmp = dstLp.optJSONObject(lmid) ?: JSONObject().also { dstLp.put(lmid, it) }
                            val lLessons = lmp.optJSONObject("lessons") ?: JSONObject().also { lmp.put("lessons", it) }
                            val rCur = rmp.optString("current_lesson_id")
                            if (rCur.isNotBlank() && lmp.optString("current_lesson_id").isBlank()) {
                                lmp.put("current_lesson_id", rCur)
                                changed = true
                            }
                            val rLessons = rmp.optJSONObject("lessons") ?: return@forEach
                            rLessons.keys().forEach { lid ->
                                val rrow = rLessons.optJSONObject(lid) ?: return@forEach
                                val lrow = lLessons.optJSONObject(lid)
                                if (lrow == null) {
                                    val copy = JSONObject(rrow.toString())
                                    CourseMastery.compactEvidence(copy.optJSONObject("mastery"))
                                    lLessons.put(lid, copy)
                                    if (rCur.isNotBlank()) lmp.put("current_lesson_id", rCur)
                                    changed = true
                                } else {
                                    for (field in listOf("mastery", "studio")) {
                                        val remote = rrow.optJSONObject(field) ?: continue
                                        if (remote.optLong("rev") > (lrow.optJSONObject(field)?.optLong("rev") ?: 0L)) {
                                            val copy = JSONObject(remote.toString())
                                            if (field == "mastery") CourseMastery.compactEvidence(copy)
                                            lrow.put(field, copy)
                                            changed = true
                                        }
                                    }
                                    val reset = rrow.optString("reset_rev").compareTo(lrow.optString("reset_rev"))
                                    val newer = rrow.optString("updated_at") > lrow.optString("updated_at")
                                    if (CourseSync.mergeLesson(lrow, rrow, LESSON_STATUS_RANK)) changed = true
                                    if (rCur.isNotBlank() && (reset > 0 || reset == 0 && newer) && lmp.optString("current_lesson_id") != rCur) {
                                        lmp.put("current_lesson_id", rCur)
                                        changed = true
                                    }
                                }
                            }
                        }
                    }
                }
                key.startsWith("comp:") -> {
                    val comp = CompetencyEvidence.ensureComp(
                        root.optJSONObject("competency") ?: JSONObject().also { root.put("competency", it) },
                    )
                    when {
                        key.startsWith("comp:fw:") -> {
                            val cid = key.removePrefix("comp:fw:").trim()
                            if (cid.isEmpty()) continue
                            val fws = comp.getJSONObject("frameworks")
                            val existing = fws.optJSONObject(cid)
                            val merged = CompetencyEvidence.mergeFramework(existing, value)
                            if (!jsonEqual(existing, merged)) {
                                fws.put(cid, merged)
                                changed = true
                            }
                        }
                        key.startsWith("comp:ev:") -> {
                            val existing = comp.getJSONObject("evidence")
                            val merged = CompetencyEvidence.mergeEvidenceMap(existing, value)
                            if (!jsonEqual(existing, merged)) {
                                comp.put("evidence", merged)
                                changed = true
                            }
                        }
                        key.startsWith("comp:ses:") -> {
                            val existing = comp.getJSONObject("sessions")
                            val merged = CompetencyEvidence.mergeSessionsMap(existing, value)
                            if (!jsonEqual(existing, merged)) {
                                comp.put("sessions", merged)
                                changed = true
                            }
                        }
                        key.startsWith("comp:rep:") -> {
                            val existing = comp.getJSONObject("reports")
                            val merged = CompetencyEvidence.mergeReportsMap(existing, value)
                            if (!jsonEqual(existing, merged)) {
                                comp.put("reports", merged)
                                changed = true
                            }
                        }
                    }
                    if (CompetencyEvidence.markStaleReports(comp).isNotEmpty()) changed = true
                }
            }
        }
        return if (changed) Store.write(desktopStateFile, root) else false
    }

    private fun progressRoot(): JSONObject = Store.readObj(androidProgressFile) ?: JSONObject().put("courses", JSONObject())
    /** 只读: 进度文件没变就复用上次解析的快照 (返回的对象不要改). */
    private fun progressRead(): JSONObject = Store.readObjCached(androidProgressFile) ?: JSONObject().put("courses", JSONObject())

    private fun courseProgress(root: JSONObject, courseId: String): JSONObject {
        val courses = root.optJSONObject("courses") ?: JSONObject().also { root.put("courses", it) }
        return courses.optJSONObject(courseId) ?: JSONObject().also { courses.put(courseId, it) }
    }

    companion object {
        // 自动同步和课程界面分别持有不同的存储实例。
        internal val lessonLock = Any()
        val stage0Pack: JSONObject by lazy {
            runCatching { JSONObject(ToolProtocol.resource("course_stage0.json")) }.getOrNull() ?: JSONObject()
        }
        const val PROGRESS_FILE = "course_android_progress.json"
        private const val MAX_SESSIONS = 500
        private const val MAX_REPORTS = 100
        private val GAOKAO_IDS = setOf("oep", "physics", "chinese", "chemistry", "biology", "gaokao_english")
        private val LESSON_STATUS_RANK = mapOf("todo" to 0, "in_progress" to 1, "done" to 2)
    }
}
