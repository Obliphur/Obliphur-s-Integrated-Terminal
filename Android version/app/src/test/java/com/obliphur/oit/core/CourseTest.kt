package com.obliphur.oit.core

import com.obliphur.oit.ai.ToolProtocol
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
    @Test fun concurrentCourseSnapshotsConvergeAfterReload() {
        fun snapshot(answer: String, reviewed: Boolean): Map<String, JSONObject> {
            val trial = JSONObject().put("answer", answer).put("updated_at", "2026-12-30T01:02:03Z")
                .put("history", JSONArray().put(JSONObject().put("answer", "旧稿")
                    .put("history", JSONArray().put(JSONObject().put("answer", "初稿")))))
            val expression = JSONObject().put("id", answer).put("phrase", if (reviewed) "Take care" else "take care")
            val wrong = JSONObject().put("id", "Q1").put("updated_at", if (reviewed) "2026-01-01T10:00:00" else "2026-01-01T10:01:00")
            if (reviewed) {
                expression.put("review_count", 1).put("srs_level", 1).put("next_review_day", "2026-12-31")
                wrong.put("corrected_img_ref", JSONObject().put("id", "img")).put("correction_verified", true)
            } else {
                expression.put("note", "备注")
                wrong.put("mastered", true)
            }
            return mapOf(
                "stage0_trials" to JSONObject().put("english", JSONObject().put("en01-i1", trial)),
                "prog:learning" to JSONObject().put("expression_bank", JSONArray().put(expression)),
                "gaokao:chemistry" to JSONObject().put("wrong_book", JSONArray().put(wrong)),
            )
        }
        for (reverse in listOf(false, true)) {
            val dir = tmpDir()
            try {
                val store = CourseProgressStore(dir)
                val docs = listOf(snapshot("A", true), snapshot("B", false))
                for (doc in if (reverse) docs.reversed() else docs) store.applySyncDoc(doc)
                val restored = CourseProgressStore(dir)
                val trial = restored.stage0Attempts("english").getJSONObject("en01-i1")
                assertEquals("B", trial.getString("answer"))
                val history = trial.getJSONArray("history")
                assertEquals(3, history.length())
                for (i in 0 until history.length()) assertFalse(history.getJSONObject(i).has("history"))
                val export = restored.syncDoc()
                val bank = (export["prog:learning"] as JSONObject).getJSONArray("expression_bank")
                assertEquals(1, bank.length())
                assertEquals("备注", bank.getJSONObject(0).getString("note"))
                assertEquals(1, bank.getJSONObject(0).getInt("review_count"))
                val wrong = (export["gaokao:chemistry"] as JSONObject).getJSONArray("wrong_book").getJSONObject(0)
                assertTrue(wrong.getBoolean("mastered") && wrong.getBoolean("correction_verified"))
                restored.applySyncDoc(mapOf("gaokao:chemistry" to JSONObject().put("wrong_resets", JSONObject().put("Q1", "1"))))
                restored.applySyncDoc(docs.first())
                val after = CourseProgressStore(dir).syncDoc()["gaokao:chemistry"] as JSONObject
                assertEquals(0, after.getJSONArray("wrong_book").length())
            } finally { dir.deleteRecursively() }
        }
    }

    @Test fun resetAndNoteEditsSurviveOldSnapshots() {
        val a = tmpDir()
        val b = tmpDir()
        try {
            val left = CourseProgressStore(a)
            val right = CourseProgressStore(b)
            fun row(store: CourseProgressStore) = (store.syncDoc()["gaokao:chemistry"] as JSONObject)
                .getJSONObject("lesson_progress").getJSONObject("H06").getJSONObject("lessons").getJSONObject("L")
            assertTrue(left.completeGaokaoLesson("chemistry", "H06", "L", "teacher", "初始"))
            val old = left.syncDoc()
            assertTrue(right.applySyncDoc(old))
            assertTrue(right.saveGaokaoLessonNote("chemistry", "H06", "L", "异端修改"))
            assertTrue(left.resetGaokaoLesson("chemistry", "H06", "L"))
            left.applySyncDoc(right.syncDoc())
            assertEquals("异端修改", row(left).getString("note"))
            assertFalse(left.saveGaokaoLessonNote("chemistry", "H06", "L", "旧草稿", "初始"))
            assertTrue(left.saveGaokaoLessonNote("chemistry", "H06", "L", ""))
            right.applySyncDoc(left.syncDoc())
            right.applySyncDoc(old)
            val restored = row(CourseProgressStore(b))
            assertEquals("todo", restored.getString("status"))
            for (field in listOf("completed_at", "passed_by", "note")) assertEquals("", restored.getString(field))
            right.completeGaokaoLesson("chemistry", "H06", "L", note = "新笔记")
            left.applySyncDoc(right.syncDoc())
            left.applySyncDoc(old)
            assertEquals("done", row(left).getString("status"))
            assertEquals("新笔记", row(left).getString("note"))
        } finally {
            a.deleteRecursively()
            b.deleteRecursively()
        }
    }

    @Test fun reviewMaterialsKeepSchedulesAndGraduations() {
        val dir = tmpDir()
        try {
            val store = CourseProgressStore(dir)
            val day = LocalDate.of(2026, 12, 31)
            val doc = JSONObject()
                .put("expression_bank", JSONArray().put(JSONObject().put("id", "e").put("phrase", "test")))
                .put("weak:music", JSONArray().put(JSONObject().put("id", "w").put("prompt", "音名")))
                .put("triggers", JSONArray().put(JSONObject().put("id", "t").put("course", "english").put("cue", "过去时间")))
            val old = mapOf("prog:learning" to doc)
            assertTrue(store.applySyncDoc(old))
            assertEquals(2, store.learningMaterials("english").size)
            assertTrue(store.reviewMaterial("english", "e", "", true, day))
            assertFalse(store.reviewMaterial("english", "e", "", true, day.plusDays(2)))
            for (offset in listOf(0L, 1L, 4L)) {
                val weak = store.learningMaterials("music").single()
                assertTrue(store.reviewMaterial("music", "w", weak.optString("sync_rev"), true, day.plusDays(offset)))
            }
            store.applySyncDoc(old)
            val restored = CourseProgressStore(dir)
            assertTrue(restored.learningMaterials("music").isEmpty())
            val export = restored.syncDoc()["prog:learning"] as JSONObject
            assertEquals("2027-01-01", export.getJSONArray("expression_bank").getJSONObject(0).getString("next_review_day"))
            assertEquals("w", export.getJSONArray("removed").getString(0))
        } finally { dir.deleteRecursively() }
    }

    @Test fun independentTestParts() {
        for (n in listOf(3, 5)) {
            val attempt = legacyActive(JSONObject(), "test", "分项题", parts = n)
            val marks = JSONObject().put("feedback", "讲评").put("detail", "第二项漏条件")
            for (i in 1..n) marks.put("part$i", if (i == 2) "条件遗漏" else "通过")
            val result = CourseMastery.grade(attempt, marks.toString())
            val history = result.getJSONArray("history")
            assertEquals(n, history.length())
            for (i in 0 until n) assertEquals(i != 1, history.getJSONObject(i).getBoolean("passed"))
            marks.remove("part2")
            assertTrue(runCatching { CourseMastery.grade(attempt, marks.toString()) }.isFailure)
        }
    }

    @Test fun sessionEvidence() {
        val question = JSONObject().put("stem", "导数").put("difficulty", "50").put("innovation", "30")
        val marks = JSONObject().put("feedback", "讲评").put("detail", "遗漏边界")
        for (i in 1..5) {
            question.put("point$i", "数学/导数$i")
            marks.put("part$i", if (i == 4) "条件遗漏" else "通过")
        }
        val m = JSONObject().put("level", 5).put("due", "2027-01-01")
        val attempt = legacyActive(
            m, "test", "导数", parts = 5,
            extra = (1..5).associate { "point$it" to "数学/导数$it" } + mapOf("difficulty" to "50", "innovation" to "30"),
        )
        val result = CourseMastery.grade(attempt, marks.toString())
        assertEquals(5, result.getInt("level"))
        assertEquals("2027-01-01", result.getString("due"))
        assertTrue(result.getString("feedback").contains("1 场、5 项、4 项通过"))
        val replay = result.put("active", attempt.getJSONObject("active"))
        val history = CourseMastery.grade(replay, marks.toString()).getJSONArray("history")
        assertEquals(5, history.length())
        val stats = JSONObject()
        CourseProfile.sessions(history).flatten().forEach { CourseProfile.accumulate(stats, it) }
        assertEquals(1, stats.getInt("sessions"))
        assertEquals(4, stats.getInt("passed"))
        assertEquals(0, stats.getJSONObject("points").getJSONArray("数学/导数4").getInt(1))
    }

    private fun tmpDir(): File = Files.createTempDirectory("oit_course_test").toFile()

    @Test
    fun classicalReadingRequiresAMatchingTextAndSyncsOnlyFreshSnapshots() {
        val dir = tmpDir()
        val peerDir = tmpDir()
        try {
            val store = CourseProgressStore(dir)
            val peer = CourseProgressStore(peerDir)
            val info = JSONObject().put("title", "师说").put("author", "韩愈").put("source", "昌黎先生集")
            val other = JSONObject().put("title", "陋室铭").put("author", "刘禹锡").put("source", "全唐文")
            val listed = store.classicalReading().request("") { _, _, sources ->
                assertTrue(sources == null)
                JSONObject().put("items", JSONArray().put(info).put(info).put(JSONObject()).put(other)).toString()
            }
            assertEquals(2, listed.items.size)
            val id = listed.items.first().id
            assertEquals("9a5bed00bac7b51f", id)
            assertTrue(listed.current == null)
            assertTrue(store.saveClassicalReading(listed))
            val first = store.syncDoc()
            val reading = store.classicalReading()
            val article = JSONObject(info.toString()).put("found", true).put("source_url", "https://example.org/shishuo")
                .put("paragraphs", JSONArray().put("古之学者必有师。师者，所以传道受业解惑也。人非生而知之者，孰能无惑？惑而不从师，其为惑也，终不解矣。"))
                .put("notes", JSONObject().put("学者", "求学的人").put("受业", "传授学业").put("解惑", "解释疑难")
                    .put("生而知之者", "天生懂得道理的人").put("从师", "跟从老师学习").put("不存在", "不应保留"))
            val opened = reading.request(id) { _, _, sources ->
                requireNotNull(sources).add("https://example.org/shishuo")
                article.toString()
            }
            assertTrue(runCatching { reading.request(id) { _, _, _ -> article.toString() } }.isFailure)
            assertTrue(runCatching { reading.request(id) { _, _, sources ->
                requireNotNull(sources).add("https://example.org/unrelated")
                article.toString()
            } }.isFailure)
            assertEquals(setOf("学者", "受业", "解惑", "生而知之者", "从师"), opened.current?.notes?.keys)
            assertEquals(opened, opened.request(id) { _, _, _ -> error("命中缓存不应再调用 AI") })
            assertTrue(store.saveClassicalReading(opened))
            assertFalse(store.saveClassicalReading(reading))
            val restored = CourseProgressStore(dir).classicalReading()
            assertEquals(opened.current, restored.current)
            for (bad in listOf("{}", "not JSON", article.put("title", "另一篇").toString(),
                article.put("title", "师说").put("paragraphs", JSONArray().put("残句")).toString())) {
                assertTrue(runCatching { restored.request(id, reload = true) { _, _, sources ->
                    requireNotNull(sources).add("https://example.org/shishuo")
                    bad
                } }.isFailure)
            }
            assertTrue(peer.applySyncDoc(store.syncDoc()))
            assertEquals(restored, peer.classicalReading())
            val otherWork = listed.items.last().copy(sourceUrl = "https://example.org/loushiming",
                paragraphs = listOf("山不在高，有仙则名。水不在深，有龙则灵。斯是陋室，惟吾德馨。苔痕上阶绿，草色入帘青。谈笑有鸿儒，往来无白丁。"),
                notes = mapOf("名" to "出名", "灵" to "灵验", "馨" to "芳香", "鸿儒" to "博学之士", "白丁" to "平民"))
            val concurrent = listed.copy(updatedMs = restored.updatedMs, selected = otherWork.id,
                items = listOf(listed.items.first(), otherWork))
            val merged = restored.merge(concurrent)
            assertEquals(merged, concurrent.merge(restored))
            assertEquals(2, merged.items.count { it.loaded })
            peer.applySyncDoc(first)
            val invalid = restored.json().put("updated_ms", restored.updatedMs + 1).put("selected", "wrong")
            peer.applySyncDoc(mapOf("gaokao:chinese" to JSONObject().put("classical", invalid)))
            assertEquals(restored, peer.classicalReading())
        } finally {
            dir.deleteRecursively()
            peerDir.deleteRecursively()
        }
    }

    @Test
    fun practiceQueueSurvivesReopenAndRejectsLateReplies() {
        val dir = tmpDir()
        try {
            val course = CourseCatalog.course("oep")!!
            val topic = CourseCatalog.curriculum(course.id)!!.topics.first()
            fun open() = CoursePractice(dir, course, "study", topic, "practice")
            val practice = open()
            val first = practice.start(listOf("第一题", "第二题"), "基础", "侧重推理")
            val store = CourseProgressStore(dir)
            store.rememberPractice(course.id, "study", topic.id, listOf("第一题", "第二题"), "侧重推理")
            assertTrue(store.recentQuestionStems(course.id, topic.id).first().contains("侧重推理"))
            assertEquals("第二题", store.recentQuestionStems(course.id, topic.id, false).first())
            val failed = practice.answer(first, "错误", CourseMark(91.0, "门槛未过", listOf("缺少推导")))
            val missed = store.mistakes(course.id).single()
            assertTrue(missed.getString("stem").contains("侧重推理"))
            assertTrue(store.setReviewed(course.id, missed.getString("id"), true))
            assertTrue(store.mistakes(course.id).single().getBoolean("reviewed"))
            assertTrue(store.recentQuestionStems(course.id, topic.id).none { it.contains("缺少推导") })
            assertFalse(failed.optBoolean("archive_error"))
            val queueFile = File(dir, "course/android_practice/${course.id}_study_${topic.id}_practice.json")
            assertFalse(Store.readObj(queueFile)?.optBoolean("archive_error") == true)
            assertTrue(runCatching { practice.next(failed) }.isFailure)
            assertTrue(runCatching { practice.answer(first, "迟到", CourseMark(92.0, "正确")) }.isFailure)
            val passed = open().answer(open().load()!!, "修正", CourseMark(75.0, "正确"))
            val second = practice.next(passed)
            assertEquals(1, second.getInt("index"))
            assertEquals("侧重推理", second.getJSONArray("questions").getJSONObject(1).getString("question_prompt"))
            val end = practice.answer(second, "答案", CourseMark(95.0, "正确"))
            assertEquals("pass", end.getString("result"))
            assertEquals(85.0, end.getDouble("score"), 0.001)
            assertFalse(File(dir, "course/course_state.json").exists())
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun assessmentRespectsBothTracksAndExamBoundary() {
        if (CourseCatalog.stage0TrialOnly) return
        val dir = tmpDir()
        try {
            val course = CourseCatalog.course("english")!!
            val topics = CourseCatalog.curriculum("english")!!.topics
            fun open(track: String, index: Int, mode: String = "lesson") =
                CoursePractice(dir, course, track, topics[index], mode)
            fun pass(p: CoursePractice) {
                val batch = p.start(listOf("试题"), "课程标准")
                p.answer(batch, "作答", CourseMark(90.0, "反馈"))
                assertTrue(runCatching { p.answer(batch, "重复提交", CourseMark(99.0, "反馈")) }.isFailure)
            }
            val store = CourseProgressStore(dir)
            val exam = open("writing", 3, "exam")
            val drillExam = open("drill", 3, "exam")
            assertTrue(runCatching { pass(open("drill", 1)) }.isFailure)
            repeat(4) { pass(open("drill", it)) }
            assertFalse(exam.canExam())
            assertFalse(store.isUnlocked("english", "drill", "1.1"))
            repeat(4) { pass(open("writing", it)) }
            assertTrue(exam.canExam())
            pass(exam)
            assertEquals(0, store.stage("english"))
            assertTrue(drillExam.canExam())
            pass(drillExam)
            assertEquals(1, store.stage("english"))
            assertFalse(exam.canExam())
            course.tracks.forEach { assertTrue(store.isUnlocked("english", it, "1.1")) }
            assertEquals(10, store.assessments("english").size)
            assertTrue(store.sessions("english").isEmpty())
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun invalidTeacherResultsDoNotPass() {
        val valid = JSONObject().put("score", 90).put("hard_gate_failed", JSONArray()).put("feedback", "好")
        assertEquals("excellent", CourseMark.parse(valid.toString()).grade)
        assertTrue(runCatching { CourseMark.parse(valid.put("score", 101).toString()) }.isFailure)
        assertTrue(runCatching { CourseMark.parse(valid.put("score", "90").toString()) }.isFailure)
        assertTrue(runCatching { CourseMark.parse("{}") }.isFailure)
    }

    @Test
    fun failedMistakeArchiveFlagPersistsInPracticeQueue() {
        val dir = tmpDir()
        try {
            val course = CourseCatalog.course("oep")!!
            val topic = CourseCatalog.curriculum(course.id)!!.topics.first()
            val practice = CoursePractice(dir, course, "study", topic, "practice")
            val batch = practice.start(listOf("需归档错题"), "基础")
            val errorsFile = File(dir, "course/android_errors_${course.id}.json")
            errorsFile.parentFile?.mkdirs()
            assertTrue(errorsFile.mkdir()) // 以目录占用文件路径，稳定模拟错题存储 I/O 失败
            val saved = practice.answer(batch, "错误作答", CourseMark(20.0, "未掌握"))
            assertTrue(saved.optBoolean("archive_error"))
            val queueFile = File(dir, "course/android_practice/${course.id}_study_${topic.id}_practice.json")
            assertTrue(Store.readObj(queueFile)?.optBoolean("archive_error") == true)
            val reopened = CoursePractice(dir, course, "study", topic, "practice").load()
            assertTrue(reopened?.optBoolean("archive_error") == true)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test fun reviewUsesRecordedTempoAndOriginalBars() {
        val notes = JSONArray(List(6) { i -> JSONObject().put("beat", i).put("dur", 1).put("midi", 60 + i) })
        val piece = JSONObject().put("notes", notes).put("time_sig", "6/8").put("start_measure", 9)
        val played = List(6) { i -> MusicMidi.Note(7.0 + i, 1.0, if (i == 4) 80 else 60 + i, 90, 0) }
        val result = CourseMusicReview(piece, played, 60.0).data()
        val rows = result.getJSONArray("位置明细")
        assertEquals(9, rows.getJSONArray(0).getInt(0))
        assertEquals(10, rows.getJSONArray(1).getInt(0))
        assertEquals(64, rows.getJSONArray(1).getJSONArray(2).getInt(0))
        val summary = result.getJSONObject("summary")
        assertEquals(5, summary.getInt("matched"))
        assertEquals(1, summary.getInt("extra"))
        assertEquals(0, summary.getInt("onset_error_ms_abs_mean"))
        assertEquals(100, summary.getInt("tempo_ratio_percent"))
        val rhythm = CourseMusicReview.rhythm(listOf(0.0, 1.0), listOf(5.0, 6.2), 60.0).data()
        assertEquals(200, rhythm.getJSONArray("位置明细").getJSONArray(1).getInt(3))
        assertFalse(rhythm.has("missing_pitch_counts"))
    }

    @Test
    fun allPerformanceSheetsCanBePlayedAndGraded() {
        val ids = CourseCatalog.curriculum("music")!!.topics.map { it.id } + (0..4).map { "$it.exam" }
        ids.forEach { id ->
            val exercises = CoursePerformance.exercises(id)
            assertEquals(3, exercises.size)
            exercises.forEach { piece ->
                val beat = 60 / piece.getDouble("target_bpm")
                val notes = piece.getJSONArray("notes").objects().map {
                    MusicMidi.Note(it.getDouble("beat") * beat, it.getDouble("dur") * beat, it.getInt("midi"), 80, 0)
                }.sortedBy { it.on }
                assertTrue(CoursePerformance.notation(piece).isNotEmpty())
                val score = CourseScore(piece)
                val follow = CourseScore.Follower(score)
                score.groups.forEach { chord ->
                    follow.press(0)
                    chord.reversed().forEach { follow.press(it.pitch) }
                    assertEquals(chord.first().beat, follow.beat, 0.0)
                    assertTrue(chord.all { it.pitch in score.keys.first()..score.keys.last() })
                }
                val mark = CoursePerformance.evaluate(piece, notes)
                assertEquals("$id ${piece.getString("title")} $mark", "excellent", mark.grade)
                assertEquals("fail", CoursePerformance.evaluate(piece, notes.map { it.copy(pitch = 0) }).grade)
            }
        }
    }

    @Test
    fun desktopLanguageUnitsAndExams() {
        if (CourseCatalog.stage0TrialOnly) return
        val dir = tmpDir()
        try {
            for (id in listOf("english", "literature")) {
                val course = CourseCatalog.course(id)!!
                for (topic in CourseCatalog.curriculum(id)!!.topics) for (track in course.tracks) {
                    for (mode in if (topic.id.endsWith(".4")) listOf("lesson", "exam") else listOf("lesson")) {
                        val p = CoursePractice(dir, course, track, topic, mode)
                        val batch = p.startLanguage("free", "这是一段节选。".repeat(10))
                        val items = batch.getJSONArray("questions").objects()
                        assertEquals(batch.getString("id"), p.load()!!.getString("id"))
                        when (track) {
                            "drill" -> {
                                assertEquals(if (mode == "lesson") 6 else 8, items.size)
                                items.forEach {
                                    val q = it.getJSONObject("english")
                                    val answer = if (q.has("sentence")) q.getString("sentence")
                                        else q.getJSONArray("options").getString(q.getInt("answer"))
                                    assertEquals(100.0, CourseLanguage.check(q, answer).score, 0.01)
                                    it.put("score", if (q.has("options")) 100 else 0).put("answer", answer)
                                }
                                assertEquals(65.0, CourseLanguage.total(items, mutableListOf()), 0.01)
                            }
                            "writing" -> {
                                val task = items.single().getJSONObject("writing")
                                assertTrue(task.getInt("min_words") > 0)
                                assertTrue(CourseLanguage.copied(task.getString("natural_exemplar"), task))
                            }
                            "reading" -> CourseLanguage.genres().forEach {
                                val row = CourseLanguage.readingRow(p.unit, it.getString("id"), "原文".repeat(30))
                                assertTrue(row.getJSONObject("reading").getJSONArray("prompts").length() >= 2)
                            }
                        }
                    }
                }
            }
        } finally { dir.deleteRecursively() }
    }

    @Test
    fun dictationDiffAndExcerptAnchors() {
        val q = JSONObject().put("sentence", "I’m sure you don't need it.")
        assertEquals(100.0, CourseLanguage.check(q, "I am sure you do not need it").score, 0.01)
        val wrong = CourseLanguage.check(q, "I am sure you do not see it")
        assertTrue(wrong.score < 100 && wrong.feedback.contains("see → need"))
        assertEquals(0.0, CourseLanguage.check(q, "").score, 0.01)
        assertTrue(CourseLanguage.anchor("春天来了，白雪消融。", "春天……消融"))
        assertFalse(CourseLanguage.anchor("春天来了，白雪消融。", "消融……春天"))
        assertFalse(CourseLanguage.anchor("春天来了，白雪消融。", "……"))
    }

    @Test
    fun theoryResumeAndCoreGate() {
        if (CourseCatalog.stage0TrialOnly) return
        val dir = tmpDir()
        try {
            val course = CourseCatalog.course("music")!!
            val topic = CourseCatalog.curriculum("music")!!.topics.first()
            fun open() = CoursePractice(dir, course, "theory", topic, "lesson")
            val practice = open()
            val initial = practice.start(emptyList(), "课程标准")
            val rows = initial.getJSONArray("questions").objects()
            assertTrue(rows.size > 5)
            var batch = open().load()!!
            for ((i, row) in rows.withIndex()) {
                val drill = row.getJSONObject("drill")
                assertEquals(drill.getString("kind"), batch.getJSONArray("questions")
                    .getJSONObject(i).getJSONObject("drill").getString("kind"))
                val ok = !drill.optBoolean("is_core_staff")
                batch = practice.answer(batch, "", TheoryItem(drill).mark(ok, 1000, 0))
                if (i < rows.lastIndex) batch = practice.next(batch)
            }
            assertEquals("fail", batch.getString("result"))
            assertTrue(batch.getJSONArray("gates").length() > 0)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun theoryBankAndLocalGrading() {
        val ids = CourseCatalog.curriculum("music")!!.topics.map { it.id } + (0..4).map { "$it.exam" }
        ids.forEach { id ->
            for (formal in if (id.endsWith("exam")) listOf(true) else listOf(false, true)) {
                val items = CourseTheory.items(id, formal)
                assertTrue(items.isNotEmpty())
                items.forEach { raw ->
                    val item = TheoryItem(raw)
                    val choice = raw.getJSONObject("target").optString("answer")
                    assertTrue(item.answer.isNotBlank())
                    assertTrue(item.correct(item.pitches, item.sound.map { it.first * 60 / item.bpm }, choice))
                    assertFalse(item.correct(listOf(1), emptyList(), "?"))
                    assertEquals(item.kind == "staff_to_key", item.staff() != null)
                    assertEquals("excellent", item.mark(true, 1000, 0).grade)
                    assertEquals("fail", item.mark(false, 1000, 0).grade)
                }
            }
        }
    }

    @Test
    fun classroomHistoryIsLocalAndFiltered() {
        val dir = tmpDir()
        try {
            val store = CourseProgressStore(dir)
            repeat(33) {
                assertTrue(store.addTurn("oep", "study", "M01", "generate", "出题", "题干 $it"))
            }
            assertTrue(store.addTurn("oep", "study", "M01", "grade", "作答", "评语"))
            assertTrue(store.addTurn("oep", "study", "M02", "generate", "出题", "另一题"))
            assertFalse(store.addTurn("oep", "study", "M01", "ask", "问题", " "))
            assertTrue(store.saveTeacher(JSONObject().put("style", "精简").put("grade", "model")))
            val reopened = CourseProgressStore(dir)
            assertEquals((32 downTo 28).map { "题干 $it" }, reopened.recentQuestionStems("oep", "M01"))
            assertEquals((32 downTo 3).map { "题干 $it" }, reopened.recentQuestionStems("oep", "M01", limit = 30))
            assertEquals("精简", reopened.teacherSettings().optString("style"))
            assertTrue(reopened.turns("music").isEmpty())
            assertTrue(reopened.sessions("oep").isEmpty())
            assertFalse(File(dir, "course/course_state.json").exists())
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun removalBeforeFirstSelectionAndLockedUnits() {
        val dir = tmpDir()
        try {
            val store = CourseProgressStore(dir)
            assertTrue(store.setCourseEnabled("music", false))
            assertFalse(store.activeCourse() == "music")
            val topic = CourseCatalog.curriculum("literature")!!.topics.first()
            assertTrue(topic.outline.isNotBlank())
            assertFalse(store.recordStudy("literature", "文学", "reading", topic.copy(id = "1.1"), 5, ""))
            assertTrue(store.recordStudy("literature", "文学", "reading", topic, 5, ""))
            assertEquals(topic.id, store.activeTopic("literature", "reading"))
            assertEquals("reading", store.activeTrack("literature"))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun stageZeroTrialKeepsOfficialProgressLockedAndTrialEvidenceSeparate() {
        if (!CourseCatalog.stage0TrialOnly) return
        val dir = tmpDir()
        try {
            assertTrue(CourseCatalog.unitIsOpen("music", "0.4"))
            assertFalse(CourseCatalog.unitIsOpen("music", "1.1"))
            assertFalse(CourseCatalog.unitIsOpen("music", "1.exam"))
            assertFalse(CourseCatalog.unitIsOpen("music", "1.bad"))
            assertTrue(CourseCatalog.unitIsOpen("oep", "M01"))

            val oldTrack = JSONObject().put("unlocked_units", JSONArray().put("0.1").put("1.1"))
                .put("unit_best_scores", JSONObject().put("1.1", JSONObject().put("score", 90).put("grade", "excellent")))
            val oldCourse = JSONObject().put("stage", 1).put("tracks", JSONObject().put("theory", oldTrack))
            assertTrue(Store.write(File(dir, "course/course_state.json"), JSONObject()
                .put("courses", JSONObject().put("music", oldCourse))))
            val store = CourseProgressStore(dir)
            assertEquals(0, store.stage("music"))
            assertFalse(store.isUnlocked("music", "theory", "1.1"))
            val sync = store.syncDoc()["prog:music"] as JSONObject
            assertEquals(1, sync.optInt("stage"))

            val pack = JSONObject(ToolProtocol.resource("course_stage0.json")).getJSONObject("music")
            val units = pack.getJSONObject("units")
            assertFalse(store.stage0TrialExamReady("music"))
            // 未完成所有单元独立任务时，保存 0.exam 必须被拒绝
            val examTaskId = pack.getJSONObject("exam").getJSONArray("independent_tasks").getJSONObject(0).getString("id")
            assertEquals("stage0_exam_requires_independent", store.saveStage0AttemptResult("music", examTaskId, "提前偷交", "0.exam", "independent"))
            units.keys().forEach { unitId ->
                val tasks = units.getJSONObject(unitId).getJSONArray("independent_tasks")
                for (index in 0 until tasks.length()) {
                    val id = tasks.getJSONObject(index).getString("id")
                    assertTrue(store.saveStage0Attempt("music", id, "初稿", unitId, "independent"))
                }
            }
            assertTrue(store.stage0TrialExamReady("music"))
            val firstTasks = units.getJSONObject("0.1").getJSONArray("independent_tasks")
            val task1 = firstTasks.getJSONObject(0).getString("id")
            val task2 = firstTasks.getJSONObject(1).getString("id")
            val retestId = units.getJSONObject("0.1").getJSONArray("delayed_retests").getJSONObject(0).getString("id")
            // 打开参考要点后修订，reference_opened 必须保留
            assertTrue(store.markStage0Reference("music", task1))
            assertTrue(store.saveStage0Attempt("music", task1, "修订稿", "0.1", "independent"))
            assertTrue(store.stage0Attempts("music").getJSONObject(task1).optBoolean("reference_opened", false))
            assertEquals(1, store.stage0Attempts("music").getJSONObject(task1).getJSONArray("history").length())
            assertTrue(store.stage0Attempts("music").getJSONObject(task1).getString("updated_at").endsWith("Z"))
            assertEquals("retest_requires_independent", store.saveStage0AttemptResult("music", retestId, "缺独立题复测", "0.1", "retest", 99))
            assertEquals("retest_not_due", store.saveStage0AttemptResult("music", retestId, "过早复测", "0.1", "retest", 2))
            assertFalse(store.saveStage0Attempt("music", retestId, "过早复测", "0.1", "retest", 2))
            val stateFile = File(dir, "course/course_state.json")
            val state = Store.readObj(stateFile)!!
            val trials = state.getJSONObject("stage0_trials").getJSONObject("music")
            // 仅回退 submitted_at（updated_at 仍为当前），复测应放行
            trials.getJSONObject(task1).put("submitted_at", "2020-01-01T00:00:00Z")
            trials.getJSONObject(task2).put("submitted_at", "2020-01-01T00:00:00Z")
            Store.write(stateFile, state)
            assertTrue(store.saveStage0Attempt("music", retestId, "隔日复测", "0.1", "retest", 2))
            val incoming = mapOf("stage0_trials" to JSONObject().put("music", JSONObject().put(
                task1, JSONObject().put("task_id", task1).put("unit_id", "0.1").put("task_kind", "independent")
                    .put("answer", "远端修订").put("updated_at", "2099-12-20T00:00:00Z")
                    .put("reference_opened", false)
                    .put("history", JSONArray().put(JSONObject().put("answer", "远端旧稿").put("updated_at", "2025-01-01T00:00:00Z"))),
            )))
            assertTrue(store.applySyncDoc(incoming))
            val merged = store.stage0Attempts("music").getJSONObject(task1)
            assertEquals("远端修订", merged.getString("answer"))
            // reference_opened 必须单调 OR 保留
            assertTrue(merged.optBoolean("reference_opened", false))
            assertEquals("reference_opened", merged.optString("feedback_state"))
            assertTrue(merged.getJSONArray("history").length() >= 2)
            assertTrue(store.syncDoc().containsKey("stage0_trials"))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun reportTrainingUsesIsolatedSessionQueuesAndConfiguredRanges() {
        val dir = tmpDir()
        try {
            val physics = CourseCatalog.course("physics")!!
            val topic = CourseCatalog.curriculum("physics")!!.topics.first { it.id == "P03" }
            val runA = CoursePractice(dir, physics, "study", topic, "practice", "launch_a")
            val runB = CoursePractice(dir, physics, "study", topic, "practice", "launch/b:1")
            assertTrue(runA.queuePath.name.contains("_report_launch_a.json"))
            assertTrue(runB.queuePath.name.contains("_report_launch_b_1.json"))
            assertTrue(runA.queuePath != runB.queuePath)

            val batchA = runA.start(listOf("题目A"), "定向训练")
            val batchB = runB.start(listOf("题目B"), "定向训练")
            assertEquals("题目A", runA.load()!!.getJSONArray("questions").getJSONObject(0).getString("stem"))
            assertEquals("题目B", runB.load()!!.getJSONArray("questions").getJSONObject(0).getString("stem"))
            assertTrue(batchA.getString("id") != batchB.getString("id"))

            val ses = CompetencyEvidence.newSession(
                courseId = "physics",
                mode = "smart",
                scope = "chapter",
                scopeIds = listOf("P03"),
                difficultyRange = 70 to 90,
                noveltyRange = 30 to 50,
                id = "ses_rep_launch_a",
            )
            assertEquals("ses_rep_launch_a", ses.getString("id"))
            val dr = ses.getJSONArray("difficulty_range")
            val nr = ses.getJSONArray("novelty_range")
            assertEquals(80, (dr.getInt(0) + dr.getInt(1)) / 2)
            assertEquals(40, (nr.getInt(0) + nr.getInt(1)) / 2)
        } finally {
            dir.deleteRecursively()
        }
    }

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
            assertEquals((32 downTo 28).map { "Q$it" }, store.recentQuestionStems("oep", "M01"))
            assertEquals((32 downTo 3).map { "Q$it" }, store.recentQuestionStems("oep", "M01", limit = 30))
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
            if (CourseCatalog.stage0TrialOnly) {
                assertEquals(0, store.stage("music"))
                assertFalse(store.isUnlocked("music", "theory", "1.1"))
                val lockedTopic = CourseTopic("1.1", "练习单元", 1, "课程概要", "", emptyList(), emptyList())
                assertFalse(store.recordStudy("music", "音乐素养", "theory", lockedTopic, 30, "整理了节奏要点"))
            } else {
                assertEquals(1, store.stage("music"))
                assertTrue(store.isUnlocked("music", "theory", "1.1"))
            }
            assertFalse(store.isUnlocked("music", "theory", "1.2"))

            val openTopic = if (CourseCatalog.stage0TrialOnly) {
                CourseTopic("0.1", "试学单元", 0, "课程概要", "", emptyList(), emptyList())
            } else {
                CourseTopic("1.1", "练习单元", 1, "课程概要", "", emptyList(), emptyList())
            }
            val recordUnit = openTopic.id
            assertTrue(store.recordStudy("music", "音乐素养", "theory", openTopic, 30, "整理了节奏要点"))
            assertTrue(store.isStudied("music", recordUnit, "theory"))
            assertFalse(store.isStudied("music", recordUnit, "performance"))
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

    /** 测试用构造在途旧版检验记录（不走已停用的 CourseMastery.start）。 */
    private fun legacyActive(
        m: JSONObject,
        mode: String,
        stem: String,
        parts: Int = 1,
        extra: Map<String, String> = emptyMap(),
    ): JSONObject {
        val next = JSONObject(m.toString())
        val active = JSONObject()
            .put("mode", mode)
            .put("stem", stem)
            .put("hints", JSONArray())
            .put("session", java.util.UUID.randomUUID().toString())
            .put("started", System.currentTimeMillis())
            .put("wait_ms", 0L)
        if (parts > 1) active.put("parts", parts)
        extra.forEach { (k, v) -> active.put(k, v) }
        return next.put("active", active)
    }

    @Test
    fun masteryStartIsRetiredAndLegacyFinishStillWorks() {
        val engine = CourseMastery
        val day = java.time.LocalDate.of(2026, 12, 30)
        // 验证生产入口 start() 已停用并抛出 IllegalStateException
        val startErr = runCatching { engine.start(JSONObject(), "practice", """{"stem":"新题"}""") }.exceptionOrNull()
        assertTrue(startErr is IllegalStateException)
        assertTrue(startErr!!.message!!.contains("旧版课时检验已停用"))

        // 在途旧检验仍支持提示、判分、纠错与历史兼容
        var state = legacyActive(JSONObject(), "practice", "第一题")
        repeat(5) { state = engine.hint(state, """{"hint":"提示 $it"}""") }
        assertTrue(runCatching { engine.hint(state, """{"hint":"多余"}""") }.isFailure)
        state = engine.grade(state, passJson, day)
        assertEquals(3, state.getInt("level"))
        assertEquals(5, state.getJSONArray("history").getJSONObject(0).getInt("hint"))
        state = legacyActive(state, "test", "第二题")
        assertTrue(runCatching { engine.hint(state, """{"hint":"不可用"}""") }.isFailure)
        listOf("{}", passJson + "extra", passJson.replace("true", "\"true\""), passJson.replace("true", "false"),
            passJson.replace("true", "true,\"passed\":true")).forEach {
            assertTrue(runCatching { engine.grade(state, it, day) }.isFailure)
        }
        state = engine.grade(state, """{"passed":false,"feedback":"重试","cause":"思路缺失","detail":"漏看条件"}""", day)
        assertEquals(0, state.getInt("level"))
        state = engine.correct(state, "条件遗漏")
        assertEquals("条件遗漏", state.getString("cause"))
        assertEquals("第二题", state.getString("source"))
        state = engine.grade(legacyActive(state, "variant", "变式一"), passJson, day)
        assertEquals(4, state.getInt("level"))
        state = engine.grade(legacyActive(state, "variant", "变式二"), passJson, day.plusDays(1))
        assertEquals(5, state.getInt("level"))
        assertEquals("2027-01-02", state.getString("due"))
        val due = day.plusDays(3)
        state = engine.grade(legacyActive(state, "review", "到期"), passJson, due)
        assertEquals(6, state.getInt("level"))
        assertEquals("", state.getString("due"))
    }

    private val passJson = """{"passed":true,"feedback":"正确","cause":"","detail":""}"""

    @Test fun gradeAndReviewUseTheSameSessionRules() {
        val day = LocalDate.of(2026, 12, 30)
        val marks = """{"part1":"通过","part2":"通过","part3":"条件遗漏","detail":"漏条件","feedback":"讲评"}"""
        val attempt = legacyActive(JSONObject(), "test", "综合题", parts = 3)
        var m = CourseMastery.grade(attempt, marks, day, answer = "我的答案")
        val row = m.getJSONArray("history").getJSONObject(2)
        assertFalse(row.has("answer"))
        assertEquals("我的答案", CourseMastery.expandedHistory(m).getJSONObject(2).getString("answer"))
        assertEquals(0, m.getInt("level"))
        val sid = row.getString("session")
        m = CourseMastery.review(m, sid, 3, "dispute")
        m = CourseMastery.review(m, sid, 3, "pass")
        assertEquals(4, m.getInt("level"))
        assertEquals("2027-01-02", m.getString("due"))
        assertEquals("", m.optString("source"))
        m = CourseMastery.review(CourseMastery.review(m, sid, 3, "dispute"), sid, 3, "fail")
        assertEquals(0, m.getInt("level"))
        assertEquals("综合题", m.getString("source"))
        m = CourseMastery.review(CourseMastery.review(m, sid, 3, "dispute"), sid, 3, "pass")
        val stats = JSONObject()
        CourseProfile.sessions(m.getJSONArray("history")).flatten().forEach { CourseProfile.accumulate(stats, it) }
        assertEquals(day.toString(), stats.getString("last_independent"))
        val due = day.plusDays(3)
        val review = legacyActive(m, "review", "复验")
        val failed = CourseMastery.grade(review, """{"passed":false,"cause":"条件遗漏","detail":"漏条件","feedback":"重试"}""", due)
        assertEquals(0, failed.getInt("level"))
        assertEquals("", failed.getString("due"))
        assertEquals("", failed.getJSONArray("history").getJSONObject(3).optString("answer"))
    }

    @Test fun sharedEvidenceSurvivesArchiveAndReview() {
        val day = LocalDate.of(2026, 12, 30)
        val answer = "同一份原始答案".repeat(40)
        val marks = JSONObject().put("feedback", "讲评").put("detail", "")
        for (i in 1..5) marks.put("part$i", "通过")
        var m = JSONObject()
        repeat(14) { n ->
            val attempt = legacyActive(m, "test", "综合题$n", parts = 5)
            val before = attempt.toString()
            m = CourseMastery.grade(attempt, marks.toString(), day, answer = answer)
            assertEquals(before, attempt.toString())
        }
        assertEquals(14, m.toString().split(answer).size - 1)
        assertEquals(20, m.getJSONObject("archive").getInt("independent"))
        assertFalse(CourseProfile.totals(m.getJSONObject("archive")).has("records"))
        val expanded = CourseMastery.expandedHistory(m)
        assertTrue(expanded.objects().all { it.getString("answer") == answer })
        val sid = expanded.getJSONObject(0).getString("session")
        val legacy = JSONObject(m.toString()).put("history", expanded)
        val disputed = CourseMastery.review(legacy, sid, 5, "dispute")
        val corrected = CourseMastery.review(JSONObject(disputed.toString()), sid, 5, "fail")
        val row = CourseMastery.expandedHistory(corrected).getJSONObject(4)
        assertEquals(answer, row.getString("answer"))
        assertEquals("综合题4", corrected.getString("source"))
        assertTrue(row.getString("detail").isNotBlank())
        assertTrue(CourseMastery.expandedHistory(corrected).getJSONObject(0).optString("detail").isBlank())
        assertEquals(14, corrected.toString().split(answer).size - 1)
    }

    @Test fun disputedSessionSurvivesFiftyMoreParts() {
        val day = LocalDate.of(2026, 12, 30)
        val first = legacyActive(JSONObject(), "test", "首题")
        val failed = CourseMastery.grade(first, """{"passed":false,"cause":"条件遗漏","detail":"漏条件","feedback":"重试"}""", day)
        val sid = failed.getJSONArray("history").getJSONObject(0).getString("session")
        var m = CourseMastery.review(failed, sid, 1, "dispute")
        val marks = JSONObject().put("feedback", "讲评").put("detail", "")
        for (i in 1..5) marks.put("part$i", "通过")
        repeat(10) {
            val attempt = legacyActive(m, "test", "题$it", parts = 5)
            m = CourseMastery.grade(attempt, marks.toString(), day)
        }
        assertEquals(51, m.getJSONArray("history").length())
        m = CourseMastery.review(JSONObject(m.toString()), sid, 1, "uphold")
        assertEquals(4, m.getInt("level"))
        assertEquals(50, m.getJSONArray("history").length())
        assertEquals(1, m.getJSONObject("archive").getInt("independent"))
    }

    @Test
    fun disputedAttemptCanBeFrozenAndVoidedWithoutAffectingProfile() {
        val day = java.time.LocalDate.of(2026, 12, 30)
        val marks = org.json.JSONObject().put("part1", "通过").put("part2", "通过").put("part3", "条件遗漏")
            .put("feedback", "逐项反馈").put("detail", "漏临界点")
        var m = legacyActive(
            JSONObject(), "test", "争议题", parts = 3,
            extra = mapOf("point1" to "求导", "point2" to "单调性", "point3" to "参数", "difficulty" to "40", "innovation" to "20"),
        )
        m = CourseMastery.grade(m, marks.toString(), day)
        val row = m.getJSONArray("history").getJSONObject(2)
        val sid = row.getString("session")
        m = CourseMastery.review(m, sid, 3, "dispute")
        assertEquals("争议中", m.getJSONArray("history").getJSONObject(2).getString("review_state"))
        m = CourseMastery.review(m, sid, 3, "void")
        assertEquals("题目作废", m.getJSONArray("history").getJSONObject(2).getString("excluded"))
        assertEquals(4, m.getInt("level"))
    }

    @Test
    fun profileAccumulatesOnlyEvictedAttemptsAndAdaptsWithoutChangingProgress() {
        val dir = tmpDir()
        val other = tmpDir()
        try {
            val day = java.time.LocalDate.of(2026, 12, 30)
            val topic = CourseTopic("H06", "平衡", null, "平衡", "浓度", emptyList(), (1..7).map { "规律$it" })
            val store = CourseProgressStore(dir)
            val track = store.gaokaoTrack("chemistry", topic)
            val lesson = track.lessons.first()
            val engine = CourseMastery
            var m = lesson.mastery
            fun point() = CourseProfile.point(lesson.copy(mastery = m), day)
            assertEquals(CourseProfile.Action.STUDY, point().action)
            assertEquals("", point().teaching)
            val wrong = """{"passed":false,"feedback":"重试","cause":"条件遗漏","detail":"遗漏"}"""
            fun grade(n: Int, mode: String, reply: String, at: java.time.LocalDate = day) {
                m = legacyActive(m, mode, "题$n")
                if (mode == "practice") m = engine.hint(m, """{"hint":"提示"}""")
                m = engine.grade(m, reply, at)
            }
            grade(1, "practice", passJson)
            assertEquals(CourseProfile.Action.TEST, point().action)
            grade(2, "test", wrong)
            assertEquals(CourseProfile.Action.VARIANT, point().action)
            grade(3, "variant", wrong)
            assertEquals(CourseProfile.Action.PREP, point().action)
            assertTrue(point().exercise.contains("条件遗漏"))
            val prep = org.json.JSONObject().put("prep", org.json.JSONObject().put("passed", true))
            assertEquals(CourseProfile.Action.VARIANT, CourseProfile.point(lesson.copy(mastery = m, studio = prep), day).action)
            grade(4, "test", passJson)
            val check = lesson.copy(mastery = m)
            val due = day.plusDays(3)
            assertEquals(CourseProfile.Action.REVIEW, CourseProfile.point(check, due).action)
            val active = lesson.copy(mastery = legacyActive(m, "review", "复验"))
            assertEquals(CourseProfile.Action.RESUME, CourseProfile.chapter(track.copy(lessons = listOf(check, active)), due).next?.action)
            grade(5, "review", passJson, due)
            for (n in 6..10) grade(n, "test", passJson, due)
            assertFalse(m.has("archive"))
            for (n in 11..15) grade(n, "test", passJson, due)
            assertEquals(5, m.getJSONObject("archive").getInt("total"))
            assertEquals(10, m.getJSONArray("history").length())
            assertEquals(15, point().total)
            assertEquals(14, point().independent)
            assertEquals(12, point().passed)
            assertEquals(1, point().assisted)
            assertEquals(1, point().reviews)
            assertEquals("条件遗漏×2", point().recurring)
            val fixed = engine.correct(m, "概念误解")
            val counts = fixed.getJSONObject("archive").getJSONObject("causes")
            assertEquals(1, counts.getInt("条件遗漏"))
            assertEquals(1, counts.getInt("概念误解"))
            assertEquals("概念误解", fixed.getJSONObject("archive").getJSONArray("records").getJSONObject(2).getString("cause"))
            assertEquals(2, m.getJSONObject("archive").getJSONObject("causes").getInt("条件遗漏"))
            val restored = engine.correct(fixed, "条件遗漏")
            assertFalse(restored.getJSONObject("archive").getJSONObject("causes").has("概念误解"))
            assertEquals("条件遗漏×2", CourseProfile.point(lesson.copy(mastery = restored), due).recurring)
            assertEquals(CourseProfile.Action.STUDY, CourseProfile.point(lesson.copy(mastery = m), due.plusDays(14)).action)
            assertEquals(CourseProfile.Action.RETEST, CourseProfile.point(lesson.copy(mastery = m), due.plusDays(15)).action)
            assertEquals(6, m.getInt("level"))
            assertTrue(store.saveMastery("chemistry", lesson, m))
            val storeB = CourseProgressStore(other)
            repeat(2) { storeB.applySyncDoc(store.syncDoc()) }
            val profile = storeB.courseProfiles("chemistry", listOf(topic), due).single().second
            assertEquals(15, profile.points.first().total)
            assertEquals(12, profile.passed)
            assertEquals(1, profile.stable)
        } finally {
            dir.deleteRecursively()
            other.deleteRecursively()
        }
    }

    @Test
    fun studioSupportsRevisionTeachBackRepairAndPrerequisiteRetry() {
        val dir = tmpDir()
        try {
            val course = CourseCatalog.course("chinese")!!
            val topic = CourseTopic("C03", "阅读写作", null, "阅读、写作", "论证", listOf("观点"), emptyList())
            val track = CourseProgressStore(dir).gaokaoTrack(course.id, topic)
            val lesson = track.lessons.last().copy(prerequisites = listOf(track.lessons.first().id))
            assertEquals(listOf("阅读", "观点"), CourseStudio.candidates(topic, lesson, track))
            var current = lesson
            fun act(mode: String, answer: String, reply: String, goal: String = "", reset: Boolean = false) {
                val next = CourseStudio.update(course, topic, current, mode, answer, goal, reset) { _, _, data ->
                    if (answer == "第二稿") assertEquals("初稿", data.getJSONObject("上一稿与反馈").getString("text"))
                    reply
                }
                current = current.copy(studio = next)
            }
            val feedback = """{"feedback":"说明理由"}"""
            act("writing", "初稿", feedback, "主题")
            assertTrue(runCatching { act("writing", "初稿", feedback) }.isFailure)
            act("writing", "第二稿", feedback)
            assertEquals(2, current.studio.getJSONObject("writing").getJSONArray("drafts").length())
            assertFalse(lesson.studio.has("writing"))
            repeat(6) { act("teach", "讲授", feedback) }
            assertTrue(runCatching { act("teach", "讲授", feedback) }.isFailure)
            act("repair", "", """{"question":"错误解答"}""")
            assertTrue(runCatching { act("repair", "改正", """{"passed":"true","feedback":"合格"}""") }.isFailure)
            act("repair", "改正", """{"passed":true,"feedback":"合格"}""")
            act("prep", "", """{"focus":"观点","question":"诊断"}""")
            act("prep", "答错", """{"passed":false,"feedback":"补习","question":"复测","outcome":"confirmed"}""")
            val pending = current.studio.getJSONObject("prep")
            assertEquals("诊断", pending.getString("previous"))
            assertEquals("复测", pending.getString("question"))
            act("prep", "改正", """{"passed":true,"feedback":"通过","question":"","outcome":"ruled_out"}""")
            assertTrue(current.studio.getJSONObject("prep").getBoolean("passed"))
            act("teach", "", "", reset = true)
            assertFalse(current.studio.has("teach"))
            assertTrue(current.studio.has("repair"))
            assertTrue(current.mastery.length() == 0)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun gaokaoContinuousLessonTrackAndSync() {
        val dirA = tmpDir()
        val dirB = tmpDir()
        try {
            val parsed = parseLessonMarkers("很好！\n[LESSON_NOTE]- 要点A\n- 要点B[/LESSON_NOTE]\n[LESSON_PASS]")
            assertTrue(parsed.passed)
            assertTrue(parsed.note.contains("要点A"))
            assertFalse(parsed.reply.contains("[LESSON_PASS]"))
            assertFalse(parsed.reply.contains("[LESSON_NOTE]"))

            val storeA = CourseProgressStore(dirA)
            val topic = CourseTopic(
                id = "H06",
                title = "化学平衡",
                stage = null,
                outline = "反应速率、平衡移动、Kp计算",
                teachingFocus = "三段式与分压",
                prerequisites = emptyList(),
                mustMemorize = (1..7).map { "必背规律 $it" },
            )
            val track0 = storeA.gaokaoTrack("chemistry", topic)
            assertEquals(2, track0.total)
            assertEquals("memory", track0.lessons[0].kind)
            assertEquals(4, track0.lessons[0].memoryIds.size)
            assertEquals(3, track0.lessons[1].memoryIds.size)

            val firstId = track0.lessons[0].id
            assertTrue(storeA.startGaokaoLesson("chemistry", "H06", firstId))
            assertEquals("in_progress", storeA.gaokaoTrack("chemistry", topic).lessons[0].status)
            assertTrue(storeA.completeGaokaoLesson("chemistry", "H06", firstId, "teacher", "必背板书", track0.lessons[0].memoryIds, track0.lessons[1].id))
            val track1 = storeA.gaokaoTrack("chemistry", topic)
            assertEquals(1, track1.completed)
            assertEquals("done", track1.lessons[0].status)
            assertEquals("必背板书", track1.lessons[0].note)
            assertEquals(track0.lessons[1].id, track1.nextLessonId)

            val storeB = CourseProgressStore(dirB)
            val docA = storeA.syncDoc()
            assertTrue(storeB.applySyncDoc(docA))
            val trackB = storeB.gaokaoTrack("chemistry", topic)
            assertEquals(1, trackB.completed)
            assertEquals("必背板书", trackB.lessons[0].note)
            val legacy = trackB.lessons.first()
            assertEquals("未验证", CourseMastery.label(legacy.mastery))
            val attempt = legacyActive(legacy.mastery, "test", "独立检验")
            assertTrue(storeB.saveMastery("chemistry", legacy, attempt))
            assertTrue(runCatching { storeB.saveMastery("chemistry", legacy, attempt) }.isFailure)
            assertTrue(storeA.applySyncDoc(storeB.syncDoc()))
            val resumed = storeA.gaokaoTrack("chemistry", topic).lessons.first()
            assertEquals("test", resumed.mastery.getJSONObject("active").getString("mode"))
            assertEquals("done", resumed.status)
            assertTrue(storeA.saveMastery("chemistry", resumed, CourseMastery.grade(resumed.mastery, passJson)))
            storeA.applySyncDoc(storeB.syncDoc())
            assertEquals(4, storeA.gaokaoTrack("chemistry", topic).lessons.first().mastery.getInt("level"))
            assertTrue(storeB.applySyncDoc(storeA.syncDoc()))
            assertEquals(4, storeB.gaokaoTrack("chemistry", topic).lessons.first().mastery.getInt("level"))
            val workshop = storeB.gaokaoTrack("chemistry", topic).lessons.first()
            val next = JSONObject().put("repair", JSONObject().put("question", "纠错题"))
            assertTrue(runCatching { storeA.saveStudio("chemistry", resumed, next) }.isFailure)
            assertTrue(storeB.saveStudio("chemistry", workshop, next))
            assertTrue(runCatching { storeB.saveStudio("chemistry", workshop, next) }.isFailure)
            val pending = storeB.syncDoc()
            assertTrue(storeA.applySyncDoc(pending))
            val synced = storeA.gaokaoTrack("chemistry", topic).lessons.first()
            assertEquals("纠错题", synced.studio.getJSONObject("repair").getString("question"))
            assertEquals(4, synced.mastery.getInt("level"))
            assertTrue(storeA.saveStudio("chemistry", synced, JSONObject()))
            storeA.applySyncDoc(pending)
            assertFalse(storeA.gaokaoTrack("chemistry", topic).lessons.first().studio.has("repair"))
        } finally {
            dirA.deleteRecursively()
            dirB.deleteRecursively()
        }
    }

    @Test fun stage0PracticeLogsAndMetricsDoNotOverwriteTrials() {
        val dir = tmpDir()
        try {
            val store = CourseProgressStore(dir)
            val err = store.saveStage0AttemptResult(
                courseId = "english",
                taskId = "eng_0_1_i1",
                answer = "This is my first independent answer.",
                unitId = "0.1",
                taskKind = "independent",
            )
            assertEquals(null, err)
            repeat(65) { i ->
                assertTrue(
                    store.appendUnitPracticeLog(
                        courseId = "english",
                        unitId = "0.1",
                        mode = if (i % 2 == 0) "similar" else "targeted_weak",
                        source = "ai",
                        score = 80.0,
                        assisted = false,
                        novel = i % 3 == 0,
                        weakTags = if (i == 64) listOf("english:0.1:chinglish") else emptyList(),
                        taskType = "writing",
                        materialRef = "ref_$i",
                        durationSec = 30,
                    )
                )
            }
            val unitLogs = store.unitPracticeLogs("english", "0.1")
            assertEquals(60, unitLogs.size)
            assertEquals("This is my first independent answer.", store.stage0Attempts("english").getJSONObject("eng_0_1_i1").getString("answer"))
            val metrics = store.stage0TrialMetrics("english")
            assertEquals(60, metrics.getInt("practice_log_count"))
            assertEquals(20, metrics.getInt("novel_practice_count"))
            assertTrue(store.stage0RecentWeakTags("english", "0.1").contains("english:0.1:chinglish"))

            val u01 = JSONObject()
                .put("title", "单元标题")
                .put("objective", "测试目标")
                .put("skill_ids", JSONArray(listOf("sk1")))
            val ctx = Stage0Practice.buildStage0PromptContext("english", "0.1", u01, "targeted_weak", listOf("t1"))
            assertTrue(ctx.contains("测试目标"))
            assertTrue(ctx.contains("targeted_weak"))
            assertTrue(ctx.contains("t1"))

            val chk = Stage0Practice.checkEnglishWriting("I very like apples,and there have many books.", 35)
            assertFalse(chk.ok)
            assertTrue(chk.spacingIssues.isNotEmpty())
            assertTrue(chk.chinglishHits.size >= 2)

            val sr01 = Stage0Practice.generateUnitSightReading("0.1", seed = 7L)
            assertEquals("treble", sr01.getString("clef"))
            assertEquals("4/4", sr01.getString("time_sig"))
            val notes01 = sr01.getJSONArray("notes")
            assertTrue(notes01.length() > 0)
            repeat(notes01.length()) { i ->
                val m = notes01.getJSONObject(i).getInt("midi")
                assertTrue(m in 60..67)
            }
            val sr05 = Stage0Practice.generateUnitSightReading("0.5", seed = 9L)
            assertEquals("grand", sr05.getString("clef"))
            val mt08 = Stage0Practice.generateMusicTheoryDrill("0.8", count = 4, seed = 11L)
            assertEquals(4, mt08.size)
            assertTrue(mt08.all { it.playSequence.isNotEmpty() && it.options.size >= 2 })

            val durText = Stage0Practice.formatUnitDuration(JSONObject().put("estimated_minutes", 35), Stage0Practice.unitPracticeSpec(null, "music", "0.4", JSONObject().put("estimated_minutes", 35)))
            assertEquals("", durText)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test fun unitPracticeLogsSyncBothDirectionsWithDesktopSchema() {
        val a = tmpDir()
        val b = tmpDir()
        val c = tmpDir()
        try {
            val sa = CourseProgressStore(a)
            val sb = CourseProgressStore(b)
            val sc = CourseProgressStore(c)
            assertTrue(
                sa.appendUnitPracticeLog(
                    courseId = "english", unitId = "0.1", mode = "targeted_weak", source = "ai",
                    score = 88.0, weakTags = listOf("tag"), taskType = "writing",
                    materialRef = "m1", durationSec = 40, skillIds = listOf("sk1"), doneIds = listOf("q1"),
                )
            )
            val docA = sa.syncDoc()
            val logs = docA["unit_practice_logs"] as JSONObject
            val arrA = logs.getJSONObject("english").getJSONArray("0.1")
            val rowA = arrA.getJSONObject(0)
            assertTrue(rowA.getString("id").startsWith("pl_"))
            assertEquals("targeted_weak", rowA.getString("practice_mode"))
            assertTrue(rowA.has("created_at"))
            assertTrue(rowA.getJSONArray("done_ids").toString().contains("q1"))
            // 模拟桌面端同步进来的记录：只有桌面字段，没有 Android 旧别名 mode / ts
            arrA.put(
                JSONObject()
                    .put("id", "pl_desktop001").put("course", "english").put("unit_id", "0.1")
                    .put("practice_mode", "similar").put("task_type", "writing").put("source", "local")
                    .put("score", JSONObject.NULL).put("assisted", false).put("novel", true)
                    .put("skill_ids", JSONArray(listOf("sk2"))).put("weak_tags", JSONArray())
                    .put("material_ref", "").put("duration_sec", 30)
                    .put("done_ids", JSONArray(listOf("q2")))
                    .put("created_at", "2026-01-02T00:00:00Z")
            )
            assertTrue(sb.applySyncDoc(docA))
            val logsB = sb.unitPracticeLogs("english", "0.1")
            assertEquals(2, logsB.size)
            val desktopRow = logsB.first { it.optString("id") == "pl_desktop001" }
            assertFalse(desktopRow.has("score"))
            assertEquals(88.0, logsB.first { it !== desktopRow }.getDouble("score"), 0.001)
            assertEquals(setOf("q1", "q2"), sb.englishDoneIds("0.1"))
            assertTrue(sb.englishDoneIds("0.2").isEmpty())
            assertEquals("similar", desktopRow.optString("mode"))
            assertEquals("similar", desktopRow.optString("practice_mode"))
            assertTrue(desktopRow.optJSONArray("done_ids").toString().contains("q2"))
            // 回传后再合并不应产生重复记录
            assertTrue(sa.applySyncDoc(sb.syncDoc()))
            assertEquals(2, sa.unitPracticeLogs("english", "0.1").size)

            // 旧版 Android 记录只有 ts/mode、没有 id：同步时必须补出稳定 id 与桌面字段
            val stateFile = File(b, "course/course_state.json")
            val rawRoot = JSONObject(stateFile.readText())
            rawRoot.getJSONObject("unit_practice_logs").getJSONObject("english").getJSONArray("0.1").put(
                JSONObject().put("ts", "2026-01-03T00:00:00Z").put("course", "english").put("unit_id", "0.1")
                    .put("mode", "similar").put("source", "local").put("assisted", false).put("novel", true)
                    .put("weak_tags", JSONArray()).put("task_type", "writing").put("material_ref", "")
                    .put("duration_sec", 20)
            )
            stateFile.writeText(rawRoot.toString())
            val exported = sb.syncDoc()["unit_practice_logs"] as JSONObject
            val exportedRows = exported.getJSONObject("english").getJSONArray("0.1")
            assertEquals(3, exportedRows.length())
            val legacy = (0 until exportedRows.length()).map { exportedRows.getJSONObject(it) }
                .first { it.optString("ts") == "2026-01-03T00:00:00Z" }
            assertTrue(legacy.getString("id").startsWith("pl_"))
            assertEquals("2026-01-03T00:00:00Z", legacy.getString("created_at"))
            assertEquals("similar", legacy.getString("practice_mode"))
            assertTrue(sc.applySyncDoc(sb.syncDoc()))
            assertEquals(3, sc.unitPracticeLogs("english", "0.1").size)
        } finally {
            a.deleteRecursively()
            b.deleteRecursively()
            c.deleteRecursively()
        }
    }
}
