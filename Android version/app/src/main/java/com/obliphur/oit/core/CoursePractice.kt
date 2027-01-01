package com.obliphur.oit.core

import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDateTime
import java.util.UUID
import kotlin.math.abs
import kotlin.math.round

/** 判分只接受结构化结果，等级和解锁由本地规则计算。 */
data class CourseMark(
    val score: Double,
    val feedback: String,
    val gates: List<String> = emptyList(),
    val excellentEligible: Boolean = true,
    val competencyEvidence: List<JSONObject> = emptyList(),
) {
    init { require(score.isFinite() && score in 0.0..100.0 && feedback.isNotBlank()) }
    val grade get() = when {
        gates.isNotEmpty() || score < 75 -> "fail"
        score >= 90 && excellentEligible -> "excellent"
        else -> "pass"
    }

    companion object {
        fun parse(text: String): CourseMark {
            val raw = text.trim().removePrefix("```json").removePrefix("```").removeSuffix("```").trim()
            val start = raw.indexOf('{')
            val end = raw.lastIndexOf('}')
            val body = if (start >= 0 && end > start) raw.substring(start, end + 1) else raw
            val obj = JSONObject(body)
            val score = (obj.get("score") as Number).toDouble()
            val gates = obj.getJSONArray("hard_gate_failed")
            val evArr = obj.optJSONArray("competency_evidence")
            val evList = if (evArr != null) evArr.objects() else emptyList()
            return CourseMark(
                score = score,
                feedback = (obj.get("feedback") as String).trim(),
                gates = List(gates.length()) { (gates.get(it) as String).trim() }.filter { it.isNotEmpty() },
                competencyEvidence = evList,
            )
        }
    }
}

private fun JSONObject.child(key: String) = optJSONObject(key) ?: JSONObject().also { put(key, it) }
private fun JSONObject.rows(key: String) = optJSONArray(key) ?: JSONArray().also { put(key, it) }

/** 课堂队列按单元和方向持久化。课程正式成绩使用与桌面相同的字段。 */
class CoursePractice(private val dir: File, val course: CourseDefinition, val track: String,
                     val topic: CourseTopic, val mode: String, private val sessionKey: String = "") {
    init {
        require(track in course.tracks.ifEmpty { listOf("study") })
        require(mode in listOf("practice", "lesson", "exam"))
        require(!CourseCatalog.stage0TrialOnly || course.id !in setOf("music", "literature", "english")) {
            "请从 Stage 0 试学页继续；试学内容不进入正式评分。"
        }
        require(CourseCatalog.unitIsOpen(course.id, topic.id)) { "试用期仅开放 Stage 0" }
        require(mode == "practice" || topic.stage != null)
        require(mode != "exam" || topic.id.endsWith(".4"))
    }
    val formal = mode != "practice"
    val performance = course.id == "music" && track == "performance"
    val theory = course.id == "music" && track == "theory"
    val language = course.id in setOf("literature", "english")
    val unit = if (mode == "exam") "${topic.stage}.exam" else topic.id
    internal val safeSessionKey: String = sessionKey.trim().replace(Regex("[^A-Za-z0-9_-]"), "_").take(40)
    private val stateFile = File(dir, "course/course_state.json")
    private val checkpoints = if (safeSessionKey.isBlank() && track == "study" && mode == "practice" && CourseProgressStore(dir).isGaokao(course.id))
        CourseResumeStore(dir, course.id) else null
    private val localFile = File(dir, "course/android_practice/${course.id}_${track}_${unit}_$mode${safeSessionKey.takeIf { it.isNotBlank() }?.let { "_report_$it" }.orEmpty()}.json")
    internal val queuePath: File get() = localFile
    private val singleFile = File(dir, "course/android_practice/${course.id}_single.json")
    private var queueFile = localFile

    private fun JSONObject.questionId() = optString("resume_id").ifEmpty { getString("id") + ":" + getInt("index") }

    private fun JSONObject.matches(saved: CourseResume): Boolean {
        val row = optJSONArray("questions")?.optJSONObject(optInt("index")) ?: return false
        return !has("result") && !row.optBoolean("ready") && questionId() == saved.id && row.optString("stem") == saved.stem
    }

    /** 同一题仅恢复草稿；另一台设备的题目使用独立的单题队列。 */
    internal fun resume(saved: CourseResume): JSONObject {
        val latest = checkpoints?.read()
        require(checkpoints != null && saved.kind == "practice" && saved.module == unit &&
            latest != null && saved.ts == latest.ts && saved.id == latest.id && saved.stem == latest.stem)
        queueFile = localFile
        val local = Store.readObj(localFile)
        if (local != null && !local.has("result")) {
            val index = local.optInt("index")
            val rows = local.optJSONArray("questions")
            if (rows != null && rows.optJSONObject(index)?.optBoolean("ready") == true &&
                saved.id == local.optString("id") + ":" + (index + 1) && rows.optJSONObject(index + 1)?.optString("stem") == saved.stem) {
                local.put("index", index + 1).put("revision", local.optInt("revision") + 1)
                check(Store.write(localFile, local))
            }
        }
        if (local?.matches(saved) != true) {
            queueFile = singleFile
            if (Store.readObj(singleFile)?.matches(saved) != true) {
                val row = JSONObject().put("stem", saved.stem).put("draft", saved.draft)
                if (saved.questionImageRefs.isNotEmpty()) {
                    row.put("question_image_refs", JSONArray(saved.questionImageRefs))
                }
                val batch = JSONObject().put("id", UUID.randomUUID().toString()).put("index", 0)
                    .put("questions", JSONArray().put(row)).put("difficulty", "同步练习")
                    .put("resume_id", saved.id).put("number", saved.number).put("started", saved.ts)
                check(Store.write(singleFile, batch))
            }
        }
        return checkNotNull(load())
    }

    internal fun saveDraft(current: JSONObject, text: String): JSONObject = update(current) { batch, row ->
        check(!row.optBoolean("ready") && !batch.has("result"))
        row.put("draft", text)
    }

    fun load(): JSONObject? = Store.readObj(queueFile)?.apply {
        val saved = checkpoints?.read()
        if (saved?.kind == "practice" && saved.module == unit && matches(saved)) {
            val row = getJSONArray("questions").getJSONObject(getInt("index"))
            row.put("draft", saved.draft)
            if (saved.questionImageRefs.isNotEmpty()) {
                row.put("question_image_refs", JSONArray(saved.questionImageRefs))
            }
        }
    }

    private fun checkpoint(batch: JSONObject, discard: Boolean = false) {
        val store = checkpoints ?: return
        val index = batch.getInt("index")
        val questions = batch.getJSONArray("questions")
        val pos = if (questions.getJSONObject(index).optBoolean("ready")) index + 1 else index
        val row = questions.optJSONObject(pos)
        check(store.update { old ->
            if (discard || batch.has("result") || row == null) {
                CourseResume(0).takeIf { old?.kind == "practice" && old.module == unit &&
                    (old.id == batch.questionId() || old.id == batch.getString("id") + ":" + pos) }
            } else CourseResume(0, "practice", unit, id = batch.optString("resume_id").ifEmpty { batch.getString("id") + ":" + pos },
                stem = row.getString("stem"), draft = row.optString("draft"), number = batch.optInt("number", pos + 1),
                questionImageRefs = CourseResume.sanitizeQuestionImageRefs(
                    row.optJSONArray("question_image_refs")?.objects().orEmpty(),
                ))
        })
    }

    fun discard(current: JSONObject): Boolean {
        val saved = load() ?: return false
        if (saved.optString("id") != current.optString("id") || saved.optInt("revision") != current.optInt("revision") ||
            saved.has("result") || !Store.delete(queueFile)) return false
        return runCatching { checkpoint(saved, discard = true) }.isSuccess
    }

    fun start(
        stems: List<String>,
        difficulty: String,
        questionPrompt: String = "",
        questionType: String = "normal",
        assessmentPlans: List<JSONArray> = emptyList(),
        questionImageRefs: List<JSONArray> = emptyList(),
    ): JSONObject {
        val drills = if (theory && stems.isEmpty()) CourseTheory.items(unit, formal).shuffled() else emptyList()
        val normType = questionType.takeIf { it in setOf("normal", "composite", "extended") } ?: "normal"
        val partCount = when (normType) { "composite" -> 3; "extended" -> 5; else -> 1 }
        val questions = if (drills.isNotEmpty()) drills.map {
            JSONObject().put("stem", it.getString("prompt")).put("drill", it)
        } else {
            require(stems.size in 1..5 && stems.all { it.isNotBlank() } && stems.distinct().size == stems.size)
            stems.mapIndexed { idx, stem ->
                JSONObject()
                    .put("stem", stem)
                    .put("question_prompt", questionPrompt.trim().take(120))
                    .put("question_type", normType)
                    .put("part_count", partCount)
                    .apply {
                        val plan = assessmentPlans.getOrNull(idx)
                        if (plan != null && plan.length() > 0) {
                            put("assessment_plan", plan)
                        }
                        val qRefs = questionImageRefs.getOrNull(idx)
                        if (qRefs != null && qRefs.length() > 0) {
                            put("question_image_refs", qRefs)
                        }
                    }
            }
        }
        return begin(questions, difficulty)
    }

    fun readEnglishDoneIds(track: String): Set<String> {
        val root = Store.readObj(stateFile) ?: return emptySet()
        val eng = root.optJSONObject("courses")?.optJSONObject("english") ?: return emptySet()
        val tname = if (track == "writing") "writing" else "drill"
        val out = linkedSetOf<String>()
        eng.optJSONObject("done_items")?.optJSONArray(tname)?.strings().orEmpty()
            .map { it.trim() }.filter { it.isNotEmpty() }.forEach { out.add(it) }
        if (tname == "writing") {
            eng.optJSONArray("sessions")?.objects().orEmpty().forEach { s ->
                if (s.optString("track") == "writing") {
                    val tid = s.optJSONObject("meta")?.optString("task_id").orEmpty().trim()
                    if (tid.isNotEmpty()) out.add(tid)
                }
            }
        }
        return out
    }

    fun markEnglishDoneIds(track: String, ids: Collection<String>) = synchronized(CourseProgressStore.lessonLock) {
        val clean = ids.map { it.trim() }.filter { it.isNotEmpty() }
        if (clean.isEmpty()) return@synchronized
        val root = Store.readObj(stateFile) ?: JSONObject()
        val eng = root.child("courses").child("english")
        val di = eng.child("done_items")
        val tname = if (track == "writing") "writing" else "drill"
        val cur = di.optJSONArray(tname)?.strings().orEmpty().map { it.trim() }.filter { it.isNotEmpty() }.toMutableList()
        val seen = cur.toMutableSet()
        var changed = false
        for (id in clean) {
            if (seen.add(id)) {
                cur.add(id)
                changed = true
            }
        }
        if (changed) {
            di.put(tname, JSONArray(cur.takeLast(400)))
            Store.write(stateFile, root)
        }
    }

    fun readEnglishAiContext(unitId: String): JSONObject {
        val root = Store.readObj(stateFile) ?: return JSONObject()
        val eng = root.optJSONObject("courses")?.optJSONObject("english") ?: return JSONObject()
        val expressions = CourseSync.expressions(root)
            .mapNotNull { it.optString("phrase").trim().takeIf { p -> p.isNotEmpty() } }.take(8)
        val weakItems = eng.optJSONArray("weak_items")?.objects().orEmpty()
            .mapNotNull { it.optString("prompt").trim().takeIf { p -> p.isNotEmpty() } }.take(6)
        val recentWeaknesses = linkedSetOf<String>()
        val recentTitles = linkedSetOf<String>()
        eng.optJSONArray("sessions")?.objects().orEmpty().takeLast(12).reversed().forEach { s ->
            s.optJSONArray("weaknesses")?.strings().orEmpty()
                .map { it.trim() }.filter { it.isNotEmpty() }.forEach { recentWeaknesses.add(it) }
            if (s.optString("track") == "writing" && s.optString("unit") == unitId) {
                val tt = s.optJSONObject("meta")?.optString("task_title").orEmpty().trim()
                if (tt.isNotEmpty()) recentTitles.add(tt)
            }
        }
        return JSONObject()
            .put("expressions", JSONArray(expressions))
            .put("weak_items", JSONArray(weakItems))
            .put("recent_weaknesses", JSONArray(recentWeaknesses.take(6)))
            .put("recent_titles", JSONArray(recentTitles.take(8)))
    }

    fun startLanguageBatch(items: List<JSONObject>, difficulty: String = "课程标准"): JSONObject {
        require(language && items.isNotEmpty())
        return begin(items, difficulty)
    }

    fun startLanguage(genre: String = "free", excerpt: String = ""): JSONObject {
        require(language)
        val items = when (track) {
            "drill" -> {
                val done = if (course.id == "english") readEnglishDoneIds("drill") else emptySet()
                CourseLanguage.drill(requireNotNull(topic.stage), mode == "exam", done)
            }
            "writing" -> {
                val done = if (course.id == "english") readEnglishDoneIds("writing") else emptySet()
                val already = course.id == "english" && CourseLanguage.writingTaskId(unit) in done
                listOf(CourseLanguage.writingRow(unit, alreadyDone = already))
            }
            "reading" -> listOf(CourseLanguage.readingRow(unit, genre, excerpt))
            else -> error(track)
        }
        return begin(items, "课程标准")
    }

    private fun begin(questions: List<JSONObject>, difficulty: String): JSONObject {
        val batch = JSONObject().put("id", UUID.randomUUID().toString()).put("index", 0)
            .put("questions", JSONArray(questions))
            .put("difficulty", difficulty).put("started", System.currentTimeMillis())
        check(Store.write(queueFile, batch))
        checkpoint(batch)
        return batch
    }

    fun update(current: JSONObject, change: (JSONObject, JSONObject) -> Unit): JSONObject {
        val batch = checkNotNull(load())
        check(batch.getString("id") == current.getString("id") && batch.getInt("index") == current.getInt("index")
            && batch.optInt("revision") == current.optInt("revision")) { tr("题目已更新，请重新进入") }
        val row = batch.getJSONArray("questions").getJSONObject(batch.getInt("index"))
        change(batch, row)
        batch.put("revision", batch.optInt("revision") + 1)
        check(Store.write(queueFile, batch))
        checkpoint(batch)
        return batch
    }

    fun answer(current: JSONObject, input: String, mark: CourseMark): JSONObject = update(current) { batch, row ->
        check(!row.optBoolean("ready") && !batch.has("result"))
        if (checkpoints != null) row.remove("draft")
        row.put("answer", input).put("feedback", mark.feedback).put("score", mark.score)
            .put("grade", mark.grade).put("gates", JSONArray(mark.gates)).put("excellent", mark.excellentEligible)
            .put("ready", formal || mark.grade != "fail")
        val questions = batch.getJSONArray("questions").objects()
        if (questions.all { it.optBoolean("ready") }) {
            val core = questions.filter { it.optJSONObject("drill")?.optBoolean("is_core_staff") == true }
            val gates = questions.flatMap { it.getJSONArray("gates").strings() }.toMutableList()
            if (core.count { it.getString("grade") == "fail" } * 4 > core.size) gates.add(tr("核心音区识谱错误率超过 25%"))
            val total = if (questions.all { it.has("english") }) CourseLanguage.total(questions, gates)
                else round(questions.map { it.getDouble("score") }.average() * 10) / 10
            val final = CourseMark(total,
                questions.joinToString("\n") { it.getString("feedback") },
                gates, questions.all { it.getBoolean("excellent") })
            batch.put("result", final.grade).put("score", final.score).put("gates", JSONArray(gates))
            if (formal) record(batch, final)
        }
    }.also { saved ->
        if (course.id == "english") {
            val row = saved.getJSONArray("questions").getJSONObject(saved.getInt("index"))
            val eid = row.optJSONObject("english")?.optString("id").orEmpty().trim()
            if (eid.isNotEmpty()) runCatching { markEnglishDoneIds("drill", listOf(eid)) }
            val wid = row.optJSONObject("writing")?.optString("task_id").orEmpty().trim()
            if (wid.isNotEmpty()) runCatching { markEnglishDoneIds("writing", listOf(wid)) }
        }
        if (mark.grade == "fail") {
            val item = saved.getJSONArray("questions").getJSONObject(saved.getInt("index"))
            if (!CourseProgressStore(dir).addMistake(course.id, track, unit, item)) {
                saved.put("archive_error", true)
                Store.write(queueFile, saved)
            } else if (saved.optBoolean("archive_error")) {
                saved.remove("archive_error")
                Store.write(queueFile, saved)
            }
        }
    }

    fun next(current: JSONObject) = update(current) { batch, row ->
        val index = batch.getInt("index") + 1
        check(row.optBoolean("ready") && index < batch.getJSONArray("questions").length())
        batch.put("index", index)
    }

    fun canExam(): Boolean = eligible(Store.readObj(stateFile)?.optJSONObject("courses")?.optJSONObject(course.id))

    private fun eligible(data: JSONObject?): Boolean {
        if (data == null || topic.stage != data.optInt("stage", 0) || !topic.id.endsWith(".4")) return false
        val tracks = data.optJSONObject("tracks") ?: return false
        return course.tracks.all {
            tracks.optJSONObject(it)?.optJSONObject("unit_best_scores")?.optJSONObject(topic.id)
                ?.optString("grade") in listOf("pass", "excellent")
        }
    }

    private fun record(batch: JSONObject, mark: CourseMark) = synchronized(CourseProgressStore.lessonLock) {
        val root = Store.readObj(stateFile) ?: JSONObject().also { check(!stateFile.exists()) }
        val data = root.child("courses").child(course.id)
        val sessions = data.rows("sessions")
        val id = "ses_" + batch.getString("id")
        check(sessions.objects().none { it.optString("id") == id }) { tr("本次考核已记录") }
        val tracks = data.child("tracks")
        for (name in course.tracks) {
            val state = tracks.child(name)
            if (!state.has("unlocked_units")) state.put("unlocked_units", JSONArray().put("0.1"))
            state.child("unit_best_scores")
            state.child("skill_mastery")
        }
        val state = tracks.getJSONObject(track)
        val unlocked = state.getJSONArray("unlocked_units")
        val now = LocalDateTime.now()
        val stage = checkNotNull(topic.stage)
        check(topic.id in unlocked.strings())
        state.put("last_practiced_at", now.toString())
        if (mode == "exam") {
            check(eligible(data))
            if (mark.grade != "fail") {
                val passed = state.passedExamStages() + stage
                state.put("exams_passed", JSONArray(passed.sorted())).put("exam_passed", true)
                val canPromote = if (course.id == "music") {
                    track == "performance" || course.tracks.all { tn ->
                        tracks.optJSONObject(tn)?.passedExamStages()?.contains(stage) == true
                    }
                } else {
                    course.tracks.all { tn ->
                        tracks.optJSONObject(tn)?.passedExamStages()?.contains(stage) == true
                    }
                }
                if (canPromote && stage < 4 && CourseCatalog.stageIsOpen(course.id, stage + 1)) {
                    data.put("stage", maxOf(data.optInt("stage", 0), stage + 1))
                    course.tracks.forEach {
                        val units = tracks.getJSONObject(it).getJSONArray("unlocked_units")
                        val first = "${stage + 1}.1"
                        if (first !in units.strings()) units.put(first)
                    }
                }
            }
        } else {
            val best = state.child("unit_best_scores")
            val previous = best.optJSONObject(unit)
            val passed = previous?.optString("grade") in listOf("pass", "excellent")
            if ((!passed && mark.grade != "fail") || (passed == (mark.grade != "fail") &&
                    mark.score >= (previous?.optDouble("score", -1.0) ?: -1.0))) {
                best.put(unit, JSONObject().put("score", mark.score).put("grade", mark.grade).put("ts", now.toString()))
            }
            val number = unit.substringAfter('.').toInt()
            val next = "$stage.${number + 1}"
            if (mark.grade != "fail" && number < 4 && CourseCatalog.unitIsOpen(course.id, next) && next !in unlocked.strings()) unlocked.put(next)
        }
        val meta = JSONObject().put("feedback", mark.feedback.take(2000))
        if (course.id == "english" && track == "writing") {
            val wRow = batch.getJSONArray("questions").objects().firstOrNull { it.has("writing") }
            val wTask = wRow?.optJSONObject("writing")
            if (wTask != null) {
                meta.put("task_id", wTask.optString("task_id").take(40))
                    .put("task_title", wTask.optString("title").take(100))
                    .put("source_excerpt", wTask.optString("source_excerpt").take(1500))
                    .put("prompt_en", wTask.optString("prompt_en").take(500))
                    .put("draft", wRow.optString("answer").take(4000))
                    .put("evaluator", "ai")
            }
        }
        sessions.put(JSONObject().put("id", id).put("course", course.id).put("unit", unit).put("track", track)
            .put("mode", mode).put("date", now.toLocalDate().toString()).put("ts", now.toString())
            .put("score", mark.score).put("grade", mark.grade).put("hard_gate_failed", JSONArray(mark.gates))
            .put("duration_sec", ((System.currentTimeMillis() - batch.getLong("started")) / 1000).coerceAtLeast(0))
            .put("breakdown", JSONObject()).put("highlights", JSONArray()).put("weaknesses", JSONArray(mark.gates))
            .put("meta", meta))
        while (sessions.length() > 400) sessions.remove(0)
        check(Store.write(stateFile, root))
    }
}

/** 来自桌面生成器的固定谱例。按同拍音高匹配，分别计算音准、节奏和触键。 */
object CoursePerformance {
    private val sheets by lazy { JSONObject(ToolProtocol.resource("course_performance.json")) }
    fun exercises(unit: String) = sheets.getJSONArray(unit).objects()

    private val names = "C C♯ D D♯ E F F♯ G G♯ A A♯ B".split(" ")
    fun name(pitch: Int) = names[pitch % 12] + (pitch / 12 - 1)
    fun notation(piece: JSONObject): String = piece.getJSONArray("notes").objects()
        .groupBy { it.getDouble("beat") }.toSortedMap().entries.joinToString("\n") { (beat, notes) ->
            "${beat + 1}   " + notes.joinToString("   +   ") {
                val midi = it.getInt("midi")
                it.optString("hand") + " " + name(midi) + " × " + it.getDouble("dur")
            }
        }

    internal fun measureLength(piece: JSONObject): Double {
        val sig = piece.optString("time_sig", "4/4").split('/')
        return (sig.first().toDoubleOrNull() ?: 4.0) * 4 / (sig.getOrNull(1)?.toDoubleOrNull() ?: 4.0)
    }

    internal fun measureNumber(piece: JSONObject, note: JSONObject, meter: Double) =
        note.optInt("measure", piece.optInt("start_measure", 1) + (note.getDouble("beat") / meter).toInt())

    internal fun match(notes: List<JSONObject>, played: List<MusicMidi.Note>): Map<Int, Int> {
        val used = mutableSetOf<Int>()
        var cursor = 0
        return notes.mapIndexedNotNull { index, note ->
            val i = (maxOf(0, cursor - 2) until minOf(played.size, cursor + 5)).firstOrNull {
                it !in used && played[it].pitch == note.getInt("midi")
            } ?: return@mapIndexedNotNull null
            used.add(i)
            cursor = maxOf(cursor, i + 1)
            index to i
        }.toMap()
    }

    fun evaluate(piece: JSONObject, take: List<MusicMidi.Note>): CourseMark {
        val played = take.sortedWith(compareBy({ it.on }, { it.pitch }))
        require(played.isNotEmpty()) { tr("尚未收到 MIDI 音符，请重新录制") }
        val notes = piece.getJSONArray("notes").objects()
            .sortedWith(compareBy({ it.getDouble("beat") }, { it.getInt("midi") }))
        val target = piece.getDouble("target_bpm")
        val sight = piece.optString("kind") == "sight_reading"
        val pairs = match(notes, played).map { (i, j) -> notes[i] to played[j] }
        val accuracy = pairs.size.toDouble() / notes.size
        val extra = minOf(0.25, (played.size - pairs.size) * 0.35 / notes.size)
        val pitch = maxOf(0.0, 40 * (accuracy - extra))
        val gaps = pairs.zipWithNext { a, b ->
            (b.first.getDouble("beat") - a.first.getDouble("beat")) to (b.second.on - a.second.on)
        }
        val tempos = gaps.filter { it.first > 0.1 && it.second > 0 }.map { it.second / it.first }.sorted()
        val beat = if (tempos.isEmpty()) 60 / target
            else (tempos[tempos.size / 2] + tempos[(tempos.size - 1) / 2]) / 2
        val bpm = if (pairs.isEmpty()) 0.0 else round(600 / maxOf(0.15, beat)) / 10
        val ratio = bpm / target
        val pauses = gaps.count { it.second / maxOf(0.15, beat) - it.first > 2 }
        val localDrifts = gaps.filter { it.first > 0.05 && it.second >= 0.0 }.map { (eb, ad) ->
            abs(ad / maxOf(0.15, beat) - eb) / maxOf(0.5, eb)
        }
        val drift = if (localDrifts.isNotEmpty()) localDrifts.average().takeIf { it.isFinite() } ?: 1.0
            else if (pairs.size == 1) 0.0 else 1.0
        val rhythm = maxOf(0.0, 45 * (1 - drift / 0.55) * minOf(1.0, accuracy / 0.6) - pauses * 8)
        var overlap = 0
        val touches = pairs.zipWithNext().filter { it.second.first.getDouble("beat") > it.first.first.getDouble("beat") }
        val clean = touches.count { (a, b) ->
            // 另一声部提前起音时，谱面要求保留的长音不算粘连。
            val end = maxOf(b.second.on, a.second.on + a.first.getDouble("dur") * beat)
            if (a.second.on + a.second.duration - end > 0.26 && piece.optString("articulation") != "legato_staccato") overlap++
            a.second.duration / (beat * a.first.getDouble("dur")) in 0.35..1.65
        }
        val touch = if (touches.isEmpty()) (if (accuracy == 1.0) 12.0 else 8 * accuracy)
            else 15 * (clean.toDouble() / touches.size - overlap * 0.12).coerceIn(0.0, 1.0)
        val score = round((pitch + rhythm + touch) * 10) / 10
        val gates = buildList {
            if (1 - accuracy + extra * 0.5 > (if (sight) 0.20 else 0.25)) add(tr("错音率过高"))
            if (sight && pauses >= 2) add(tr("视奏停顿过多"))
            if (!sight && ((ratio < 0.75) || (isEmpty() && score >= 75 && ratio < 0.85))) add(tr("未达到目标速度"))
        }
        val hits = pairs.mapTo(mutableSetOf()) { it.first }
        val meter = measureLength(piece)
        val misses = notes.filterNot { it in hits }.map { measureNumber(piece, it, meter) }.distinct()
        val review = if (misses.isEmpty()) "" else "\n" + tr("漏音小节") + " · " + misses.joinToString(", ")
        return CourseMark(score, tr("命中 {hit}/{total} · {bpm} BPM", "hit" to pairs.size, "total" to notes.size,
            "bpm" to bpm) + "\n" + tr("音准 {p}/40 · 节奏 {r}/45 · 触键 {t}/15",
            "p" to round(pitch).toInt(), "r" to round(rhythm).toInt(), "t" to round(touch).toInt()) + review, gates, ratio >= 1)
    }
}
