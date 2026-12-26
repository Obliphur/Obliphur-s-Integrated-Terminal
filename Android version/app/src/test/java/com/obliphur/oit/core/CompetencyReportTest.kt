package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId

class CompetencyReportTest {
    @Test
    fun teachingEpisodeAttribution() {
        val session = JSONObject().put("id", "s").put("course_id", "oep")
        fun record(id: String) = TeachingOutcome.recordEpisode(session, id, "worked_example",
            "M01", listOf("a"), listOf("q"), 100L)
        assertTrue(record("ep"))
        assertFalse(record("ep"))
        val sessions = CompetencyEvidence.mergeSessionsMap(JSONObject().put("s", session),
            JSONObject().put("s", JSONObject().put("id", "s").put("course_id", "oep").put("updated_at", 200)))
        val rows = (0..4).map { i ->
            JSONObject().put("session_id", "s").put("course_id", "oep").put("chapter_id", "M01")
                .put("question_id", "q").put("ability_id", "a").put("part_index", i).put("passed", i < 3)
                .put("effective_mode", "test").put("id", "e$i").put("submitted_at", 101L)
        }
        val sample = TeachingOutcome.strategySamples(rows + rows, sessions).single()
        assertEquals(5, sample.getJSONArray("outcome_ids").length())
        assertFalse(rows[0].has("teaching_strategy"))
        val stats = LearningAnalytics.computeStrategyEffectiveness(listOf(sample), "oep", 1)
        assertFalse(stats.getJSONObject("recommended").getBoolean("actionable"))
        assertEquals(0.6, stats.getJSONObject("recommended").getDouble("independent_pass_rate"), 0.001)
        for ((key, value) in mapOf("assisted" to true, "voided" to true, "converted_to_practice" to true,
            "submitted_at" to 99, "chapter_id" to "M02", "ability_id" to "b", "hint_count" to 1)) {
            val invalid = JSONObject(rows[0].toString()).put(key, value)
            assertTrue(TeachingOutcome.strategySamples(listOf(invalid), sessions).isEmpty())
        }
        assertTrue(record("other"))
        assertTrue(TeachingOutcome.strategySamples(rows, JSONObject().put("s", session)).isEmpty())

        // 6 种正交核心策略对齐、旧策略别名归一化、延迟关联并集与 L0→L1→L3/L4 判定
        assertEquals(6, LearningAnalytics.strategyLabels.size)
        assertEquals(6, TeachingPolicy.specs.size)
        assertEquals(LearningAnalytics.strategyLabels.keys, TeachingPolicy.specs.keys)

        val sesLink = JSONObject().put("id", "s_link").put("course_id", "oep")
        assertTrue(
            TeachingOutcome.recordEpisode(
                sesLink, "ep_l1", "visual_model_first", "M02",
                listOf("a1"), emptyList(), 1000L,
                knowledgeType = "visual", stage = "lesson", allowEmptyQuestions = true,
            ),
        )
        assertEquals("ep_l1", TeachingOutcome.linkEpisodeQuestion(sesLink, "M02", listOf("a1"), "q_after", 2000L))
        val remoteEp = JSONObject(sesLink.getJSONObject("teaching_episodes").getJSONObject("ep_l1").toString())
            .put("question_ids", JSONArray(listOf("q_remote")))
        val mergedSes = CompetencyEvidence.mergeSessionsMap(
            JSONObject().put("s_link", sesLink),
            JSONObject().put("s_link", JSONObject().put("id", "s_link").put("course_id", "oep")
                .put("teaching_episodes", JSONObject().put("ep_l1", remoteEp))),
        )
        val mergedQ = mergedSes.getJSONObject("s_link").getJSONObject("teaching_episodes")
            .getJSONObject("ep_l1").getJSONArray("question_ids")
        assertEquals(2, mergedQ.length())

        assertNull(TeachingPolicy.selectStrategy(emptyList(), JSONObject(), "oep", effectiveMode = "test"))
        assertNull(TeachingPolicy.selectStrategy(emptyList(), JSONObject(), "oep", stage = "exam"))
        assertNull(TeachingPolicy.selectStrategy(emptyList(), JSONObject(), "oep", adaptiveEnabled = false))
        val manual = TeachingPolicy.selectStrategy(emptyList(), JSONObject(), "oep", manualStrategy = "socratic_questioning")
        assertEquals("scaffolded", manual?.optString("strategy_id"))
        assertEquals("manual", manual?.optString("selection_reason"))
        val legacySes = JSONObject().put("id", "s_leg").put("course_id", "oep")
        assertTrue(TeachingOutcome.recordEpisode(legacySes, "ep_leg", "error_diagnosis", "M01", listOf("a"), listOf("q_leg"), 100L))
        assertEquals("free_output_first", legacySes.getJSONObject("teaching_episodes").getJSONObject("ep_leg").getString("strategy_id"))

        val singleSes = JSONObject().put("id", "s1").put("course_id", "oep")
        val evList = mutableListOf<JSONObject>()
        repeat(15) { i ->
            val qid = "qa_$i"
            TeachingOutcome.recordEpisode(
                singleSes, "ep_a_$i", "visual_model_first", "M01",
                listOf("a"), listOf(qid), 100L + i * 10L, knowledgeType = "visual", stage = "lesson",
            )
            evList.add(
                JSONObject().put("id", "ev_a_$i").put("course_id", "oep").put("chapter_id", "M01")
                    .put("ability_id", "a").put("session_id", "s1").put("question_id", qid)
                    .put("part_index", 0).put("passed", true).put("submitted_at", 105L + i * 10L)
                    .put("submitted_day", "2026-12-20").put("effective_mode", "test"),
            )
        }
        val sesMap = JSONObject().put("s1", singleSes)
        val l1 = TeachingPolicy.evaluatePolicyState(evList, sesMap, "oep", knowledgeType = "visual", stage = "lesson")
        assertEquals("L1", l1.getString("level"))
        assertFalse(l1.getBoolean("actionable"))

        repeat(14) { i ->
            val qid = "qb_$i"
            TeachingOutcome.recordEpisode(
                singleSes, "ep_b_$i", "worked_example", "M01",
                listOf("a"), listOf(qid), 100L + i * 10L, knowledgeType = "visual", stage = "lesson",
            )
            evList.add(
                JSONObject().put("id", "ev_b_$i").put("course_id", "oep").put("chapter_id", "M01")
                    .put("ability_id", "a").put("session_id", "s1").put("question_id", qid)
                    .put("part_index", 0).put("passed", i < 5).put("submitted_at", 105L + i * 10L)
                    .put("submitted_day", "2026-12-20").put("effective_mode", "test"),
            )
        }
        val l3 = TeachingPolicy.evaluatePolicyState(evList, sesMap, "oep", knowledgeType = "visual", stage = "lesson")
        assertTrue(l3.getString("level") in setOf("L3", "L4"))
        assertTrue(l3.getBoolean("actionable"))
        val rep = TeachingPolicy.buildTeachingEffectReport(evList, sesMap, "oep")
        assertTrue(rep.getString("headline").contains("直观与情境建模"))

        val dir = tmpDir()
        try {
            val cs = CourseProgressStore(dir)
            assertTrue(cs.adaptiveTeachingEnabled())
            assertTrue(cs.setAdaptiveTeaching(false))
            assertFalse(cs.adaptiveTeachingEnabled())
            assertTrue(cs.setAdaptiveTeaching(true))
            assertTrue(cs.adaptiveTeachingEnabled())
            val meta = cs.syncDoc()["meta"] as JSONObject
            assertTrue(meta.getBoolean("adaptive_teaching"))
        } finally {
            dir.deleteRecursively()
        }
    }

    private val testZone: ZoneId = ZoneId.of("Asia/Shanghai")

    private fun tmpDir(): File = Files.createTempDirectory("oit-comp-test-").toFile()

    private fun epochMs(year: Int, month: Int, day: Int, hour: Int, minute: Int = 0): Long =
        LocalDateTime.of(year, month, day, hour, minute).atZone(testZone).toInstant().toEpochMilli()

    private fun makeEvidence(
        id: String,
        questionId: String,
        partIndex: Int = 0,
        partCount: Int = 1,
        courseId: String = "oep",
        chapterId: String = "M01",
        abilityId: String = "ab_case_analysis",
        dimensionId: String = "dim_logic",
        sessionId: String = "ses_1",
        mode: String = "independent",
        effectiveMode: String = "",
        assisted: Boolean = false,
        hintCount: Int = 0,
        convertedToPractice: Boolean = false,
        passed: Boolean = true,
        cause: String = "",
        contextTag: String = "ctx_default",
        submittedDay: String = "2026-12-10",
        submittedAt: Long = epochMs(2026, 12, 10, 10, 0),
        targetLevel: String = "III",
        difficulty: Int = 55,
        novelty: Int = 45,
        dueDay: String = "",
    ): JSONObject = CompetencyEvidence.normalizeEvidence(
        JSONObject()
            .put("id", id)
            .put("session_id", sessionId)
            .put("question_id", questionId)
            .put("part_index", partIndex)
            .put("part_count", partCount)
            .put("course_id", courseId)
            .put("chapter_id", chapterId)
            .put("ability_id", abilityId)
            .put("dimension_id", dimensionId)
            .put("mode", mode)
            .put("effective_mode", effectiveMode)
            .put("assisted", assisted)
            .put("hint_count", hintCount)
            .put("converted_to_practice", convertedToPractice)
            .put("passed", passed)
            .put("cause", cause)
            .put("context_tag", contextTag)
            .put("submitted_day", submittedDay)
            .put("submitted_at", submittedAt)
            .put("target_level", targetLevel)
            .put("difficulty", difficulty)
            .put("novelty", novelty)
            .put("due_day", dueDay),
        zoneId = testZone,
    )

    private fun seedProposalScenario(comp: JSONObject) {
        CompetencyEvidence.ensureComp(comp)
        comp.getJSONObject("frameworks").put("oep", CompetencyFramework.buildPilot("oep"))
        val ses = CompetencyEvidence.newSession(
            courseId = "oep",
            deviceId = "android-1",
            mode = "smart",
            scope = "chapter",
            scopeIds = listOf("M01"),
            startedAtMs = epochMs(2026, 12, 10, 9, 0),
            id = "ses_1",
        )
        CompetencyEvidence.recordActiveSpan(ses, epochMs(2026, 12, 10, 9, 0), epochMs(2026, 12, 10, 9, 25))
        comp.getJSONObject("sessions").put("ses_1", ses)

        // Q1 独立综合题（3 小问：2 通过，1 未通过「条件遗漏」）
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_q1_p0", questionId = "q1", partIndex = 0, partCount = 3,
                abilityId = "ab_func_modeling", dimensionId = "dim_model",
                passed = true, contextTag = "func_param_case", submittedAt = epochMs(2026, 12, 10, 9, 5),
            ),
        )
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_q1_p1", questionId = "q1", partIndex = 1, partCount = 3,
                abilityId = "ab_boundary_check", dimensionId = "dim_calc",
                passed = true, contextTag = "func_param_case", submittedAt = epochMs(2026, 12, 10, 9, 8),
            ),
        )
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_q1_p2", questionId = "q1", partIndex = 2, partCount = 3,
                abilityId = "ab_case_analysis", dimensionId = "dim_logic",
                passed = false, cause = "条件遗漏", contextTag = "func_param_case",
                submittedAt = epochMs(2026, 12, 10, 9, 10),
            ),
        )

        // Q2 提示后变式（1 小问，hint_count=2，通过）
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_q2_p0", questionId = "q2", partIndex = 0, partCount = 1,
                abilityId = "ab_case_analysis", dimensionId = "dim_logic",
                mode = "practice", effectiveMode = "practice", assisted = true, hintCount = 2,
                passed = true, contextTag = "func_param_variant", submittedAt = epochMs(2026, 12, 10, 9, 15),
            ),
        )

        // Q3 不同情境独立常规题（1 小问，通过）
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_q3_p0", questionId = "q3", partIndex = 0, partCount = 1,
                abilityId = "ab_case_analysis", dimensionId = "dim_logic",
                passed = true, contextTag = "abs_piecewise", submittedAt = epochMs(2026, 12, 10, 9, 22),
            ),
        )
    }

    private fun findSubAbility(profile: JSONObject, abilityId: String): JSONObject? {
        val dims = profile.optJSONArray("dimensions") ?: return null
        for (i in 0 until dims.length()) {
            val subs = dims.optJSONObject(i)?.optJSONArray("sub_abilities") ?: continue
            for (j in 0 until subs.length()) {
                val ab = subs.optJSONObject(j) ?: continue
                if (ab.optString("id") == abilityId) return ab
            }
        }
        return null
    }

    private fun findDimension(profile: JSONObject, dimId: String): JSONObject? {
        val dims = profile.optJSONArray("dimensions") ?: return null
        for (i in 0 until dims.length()) {
            val dim = dims.optJSONObject(i) ?: continue
            if (dim.optString("id") == dimId) return dim
        }
        return null
    }

    private fun jsonKeys(obj: JSONObject): Set<String> = obj.keys().asSequence().toSet()

    @Test
    fun proposalMathFunctionThreeQuestionScenario() {
        val comp = JSONObject()
        seedProposalScenario(comp)

        val overview = LearningReport.computeOverview(
            comp = comp,
            courseId = "oep",
            preset = "custom",
            startDay = "2026-12-10",
            endDay = "2026-12-10",
            zoneId = testZone,
        )
        assertEquals(3, overview.getInt("completed_questions"))
        assertEquals(2, overview.getInt("independent_questions"))
        assertEquals(1, overview.getInt("assisted_questions"))
        assertEquals(3, overview.getInt("independent_part_passed"))
        assertEquals(4, overview.getInt("independent_part_total"))
        assertEquals(0.75, overview.getDouble("independent_part_rate"), 1e-6)
        assertEquals(1, overview.getInt("hint_used_questions"))
        assertFalse(overview.getBoolean("duration_missing"))

        val profile = CompetencyEvidence.computeProfile(
            comp = comp,
            courseId = "oep",
            startDay = "2026-12-10",
            endDay = "2026-12-10",
            zoneId = testZone,
        )
        val abCase = findSubAbility(profile, "ab_case_analysis")
        assertNotNull(abCase)
        abCase!!
        assertEquals("", abCase.getString("confirmed_level"))
        assertEquals("有失误记录", abCase.getString("status"))
        assertEquals(3, abCase.getInt("observation_count"))
        assertEquals(2, abCase.getInt("independent_count"))
        assertTrue(abCase.getInt("assisted_count") >= 1)
    }

    @Test
    fun zeroExtraAiCalls() {
        val comp = JSONObject()
        seedProposalScenario(comp)

        // 统计、画像、列表、对比均无需任何聊天回调
        val ov = LearningReport.computeOverview(comp, "oep", "custom", "2026-12-10", "2026-12-10", zoneId = testZone)
        val profile = CompetencyEvidence.computeProfile(comp, "oep", "2026-12-10", "2026-12-10", zoneId = testZone)
        val initialList = LearningReport.listReports(comp, "oep")
        assertEquals(3, ov.getInt("completed_questions"))
        assertEquals(3, profile.getInt("valid_axes_count"))
        assertEquals(0, initialList.length())

        val fakeCommentaryJson = JSONObject()
            .put("progress", "能够独立完成函数性质与边界分析。")
            .put("issues", "含参分类讨论仍有条件遗漏。")
            .put("suggestion", "换新情境再做 1 次独立复验。")
            .put("full_text", "整体表现稳定，建议重点补齐分类讨论端点。")
            .toString()

        var calls = 0
        val (rep1, created1, err1) = LearningReport.generateCommentary(
            comp = comp,
            courseId = "oep",
            reportType = "daily",
            startDay = "2026-12-10",
            endDay = "2026-12-10",
            chat = { _, _ -> calls += 1; fakeCommentaryJson },
        )
        assertNotNull(rep1)
        assertTrue(created1)
        assertEquals("", err1)
        assertEquals(1, calls)

        // 匹配已有报告且 forceRegenerate=false：直接复用，0 次模型调用
        var reuseCalls = 0
        val (repReuse, createdReuse, errReuse) = LearningReport.generateCommentary(
            comp = comp,
            courseId = "oep",
            reportType = "daily",
            startDay = "2026-12-10",
            endDay = "2026-12-10",
            forceRegenerate = false,
            chat = { _, _ -> reuseCalls += 1; fakeCommentaryJson },
        )
        assertNotNull(repReuse)
        assertFalse(createdReuse)
        assertEquals("", errReuse)
        assertEquals(rep1!!.getString("id"), repReuse!!.getString("id"))
        assertEquals(0, reuseCalls)

        // compareReports 无需模型调用
        val diff = LearningReport.compareReports(rep1, repReuse)
        assertEquals(0, diff.getInt("completed_questions_delta"))
        assertFalse(diff.getBoolean("composition_shifted"))

        // 0 有效记录区间：0 次模型调用
        var emptyCalls = 0
        val (repEmpty, createdEmpty, errEmpty) = LearningReport.generateCommentary(
            comp = comp,
            courseId = "oep",
            reportType = "daily",
            startDay = "2026-12-01",
            endDay = "2026-12-02",
            chat = { _, _ -> emptyCalls += 1; fakeCommentaryJson },
        )
        assertNull(repEmpty)
        assertFalse(createdEmpty)
        assertTrue(errEmpty.isNotBlank())
        assertEquals(0, emptyCalls)

        // 强制重新生成失败：严格只调用 1 次（不重试），且保留既有报告与统计
        val beforeCount = LearningReport.listReports(comp, "oep").length()
        val beforeFullText = rep1.getJSONObject("teacher_commentary").getString("full_text")
        var failCalls = 0
        val (repFail, createdFail, errFail) = LearningReport.generateCommentary(
            comp = comp,
            courseId = "oep",
            reportType = "daily",
            startDay = "2026-12-10",
            endDay = "2026-12-10",
            forceRegenerate = true,
            chat = { _, _ -> failCalls += 1; throw RuntimeException("network timeout") },
        )
        assertNull(repFail)
        assertFalse(createdFail)
        assertTrue(errFail.contains("network timeout"))
        assertEquals(1, failCalls)
        val afterList = LearningReport.listReports(comp, "oep")
        assertEquals(beforeCount, afterList.length())
        assertEquals(
            beforeFullText,
            comp.getJSONObject("reports").getJSONObject(rep1.getString("id"))
                .getJSONObject("teacher_commentary").getString("full_text"),
        )
        assertEquals(
            3,
            LearningReport.computeOverview(comp, "oep", "custom", "2026-12-10", "2026-12-10", zoneId = testZone)
                .getInt("completed_questions"),
        )
    }

    @Test
    fun crossDeviceSyncDedupeRegradeAndStaleReport() {
        val dirA = tmpDir()
        val dirB = tmpDir()
        try {
            val storeA = CourseProgressStore(dirA)
            val storeB = CourseProgressStore(dirB)

            val compA = JSONObject()
            seedProposalScenario(compA)
            val commentaryText = "Q1 第 3 小问在分类讨论时存在条件遗漏。"
            val (report, created, err) = LearningReport.generateCommentary(
                comp = compA,
                courseId = "oep",
                reportType = "daily",
                startDay = "2026-12-10",
                endDay = "2026-12-10",
                chat = { _, _ ->
                    JSONObject()
                        .put("progress", "完成 3 道题")
                        .put("issues", commentaryText)
                        .put("suggestion", "补充端点检验")
                        .put("full_text", commentaryText)
                        .toString()
                },
            )
            assertTrue(created)
            assertEquals("", err)
            assertNotNull(report)
            val repId = report!!.getString("id")
            assertFalse(report.getBoolean("stale_by_regrade"))
            assertTrue(storeA.saveCompetency(compA))

            // 同步到对端 B，并重复同步确保幂等不虚增
            val docA = storeA.syncDoc()
            val compOnlyA = docA.filterKeys { it.startsWith("comp:") }
            assertTrue(storeB.applySyncDoc(docA))
            // 仅重复同步 comp:* 必须返回 false（完全幂等）
            assertFalse(storeB.applySyncDoc(compOnlyA))
            // 重复同步完整 docA（含 meta）也不得虚增计数或记录数
            storeB.applySyncDoc(docA)
            assertEquals(5, storeB.competency().getJSONObject("evidence").length())
            assertEquals(1, storeB.competency().getJSONObject("reports").length())

            val ovB = LearningReport.computeOverview(
                storeB.competency(), "oep", "custom", "2026-12-10", "2026-12-10", zoneId = testZone,
            )
            assertEquals(3, ovB.getInt("completed_questions"))
            assertEquals(3, ovB.getInt("independent_part_passed"))
            assertEquals(4, ovB.getInt("independent_part_total"))

            // 在 B 端对 Q1 失败项改判为通过
            val regraded = storeB.regradeCompetencyEvidence("ev_q1_p2", passed = true, cause = "")
            assertNotNull(regraded)
            regraded!!
            assertEquals(2L, regraded.getLong("rev"))
            assertTrue(regraded.getBoolean("passed"))
            assertFalse(regraded.getBoolean("original_passed"))
            assertEquals("条件遗漏", regraded.getString("original_cause"))
            assertEquals("2026-12-10", regraded.getString("submitted_day"))

            // 同步回 A 端
            assertTrue(storeA.applySyncDoc(storeB.syncDoc()))
            val compAAfter = storeA.competency()
            val ovAAfter = LearningReport.computeOverview(
                compAAfter, "oep", "custom", "2026-12-10", "2026-12-10", zoneId = testZone,
            )
            assertEquals(3, ovAAfter.getInt("completed_questions"))
            assertEquals(4, ovAAfter.getInt("independent_part_passed"))
            assertEquals(4, ovAAfter.getInt("independent_part_total"))

            val repAfter = compAAfter.getJSONObject("reports").getJSONObject(repId)
            assertTrue(repAfter.getBoolean("stale_by_regrade"))
            assertEquals(commentaryText, repAfter.getJSONObject("teacher_commentary").getString("full_text"))
        } finally {
            dirA.deleteRecursively()
            dirB.deleteRecursively()
        }
    }

    @Test
    fun crossPlatformJsonSchemaInterop() {
        val dir = tmpDir()
        try {
            val fw = CompetencyFramework.buildPilot("oep")
            val (ok, errs) = CompetencyFramework.validate(fw)
            assertTrue("框架校验失败: $errs", ok)
            assertTrue(
                jsonKeys(fw).containsAll(
                    setOf("course_id", "version", "generated_at", "model", "dimensions", "chapter_targets", "knowledge_points", "diff_log"),
                ),
            )
            val dim0 = fw.getJSONArray("dimensions").getJSONObject(0)
            assertTrue(jsonKeys(dim0).containsAll(setOf("id", "name", "description", "weight", "sub_abilities")))
            val ab0 = dim0.getJSONArray("sub_abilities").getJSONObject(0)
            assertTrue(
                jsonKeys(ab0).containsAll(setOf("id", "name", "description", "criteria", "knowledge_points", "chapter_ids")),
            )
            assertEquals(setOf("I", "II", "III", "IV", "V"), jsonKeys(ab0.getJSONObject("criteria")))

            val ev = CompetencyEvidence.normalizeEvidence(
                JSONObject()
                    .put("id", "ev_schema")
                    .put("course_id", "oep")
                    .put("question_id", "q_schema")
                    .put("ability_id", "ab_case_analysis")
                    .put("passed", true)
                    .put("submitted_at", epochMs(2026, 12, 10, 10, 0)),
                zoneId = testZone,
            )
            val expectedEvKeys = setOf(
                "id", "session_id", "question_id", "part_index", "part_count",
                "course_id", "chapter_id", "lesson_id", "ability_id", "dimension_id",
                "knowledge_points", "difficulty", "novelty", "mode", "effective_mode",
                "assisted", "hint_count", "converted_to_practice", "passed", "cause",
                "evidence_text", "context_tag", "submitted_at", "submitted_day", "rev",
                "original_passed", "original_cause", "original_evidence_text", "voided",
                "device_id", "framework_version", "target_level", "due_day",
            )
            assertTrue("缺少证据字段: ${expectedEvKeys - jsonKeys(ev)}", jsonKeys(ev).containsAll(expectedEvKeys))
            assertEquals("2026-12-10", ev.getString("submitted_day"))
            assertTrue(ev.getString("effective_mode").isNotBlank())

            val store = CourseProgressStore(dir)
            val comp = JSONObject()
            seedProposalScenario(comp)
            LearningReport.generateCommentary(
                comp = comp,
                courseId = "oep",
                reportType = "daily",
                startDay = "2026-12-10",
                endDay = "2026-12-10",
                chat = { _, _ -> """{"progress":"p","issues":"i","suggestion":"s","full_text":"f"}""" },
            )
            assertTrue(store.saveCompetency(comp))

            val doc = store.syncDoc()
            assertTrue(doc.containsKey("comp:fw:oep"))
            assertTrue(doc.containsKey("comp:ev:oep"))
            assertTrue(doc.containsKey("comp:ses:oep"))
            assertTrue(doc.containsKey("comp:rep:oep"))

            val evMap = doc["comp:ev:oep"] as JSONObject
            val sampleEv = evMap.getJSONObject("ev_q1_p2")
            assertTrue(sampleEv.has("submitted_day"))
            assertTrue(sampleEv.has("effective_mode"))

            val sesMap = doc["comp:ses:oep"] as JSONObject
            val sampleSes = sesMap.getJSONObject("ses_1")
            assertTrue(sampleSes.has("active_spans"))

            val repMap = doc["comp:rep:oep"] as JSONObject
            val repKey = repMap.keys().next()
            val sampleRep = repMap.getJSONObject(repKey)
            assertTrue(sampleRep.has("stale_by_regrade"))
            assertTrue(sampleRep.has("cited_evidence_revs"))
            assertTrue(sampleRep.has("cited_evidence_ids"))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun fivePartDedupeLevelVCrossDayReviewAndConsecutiveFailures() {
        val comp = CompetencyEvidence.ensureComp(JSONObject())
        comp.getJSONObject("frameworks").put("oep", CompetencyFramework.buildPilot("oep"))

        // 5 个小问共用同一 (question_id, ability_id)：计 1 题、5 小问、1 次观察，不可单独确认等级
        for (i in 0 until 5) {
            CompetencyEvidence.upsertEvidence(
                comp,
                makeEvidence(
                    id = "ev_ext_$i",
                    questionId = "q_ext",
                    partIndex = i,
                    partCount = 5,
                    abilityId = "ab_case_analysis",
                    dimensionId = "dim_logic",
                    passed = true,
                    contextTag = "ctx_ext_$i", // 同题下不同标签仍应归并为 1 次观察
                    submittedDay = "2026-12-10",
                    submittedAt = epochMs(2026, 12, 10, 10, i),
                    targetLevel = "V",
                ),
            )
        }
        val ovExt = LearningReport.computeOverview(comp, "oep", "custom", "2026-12-10", "2026-12-10", zoneId = testZone)
        assertEquals(1, ovExt.getInt("completed_questions"))
        assertEquals(5, ovExt.getInt("independent_part_passed"))
        assertEquals(5, ovExt.getInt("independent_part_total"))

        val profExt = CompetencyEvidence.computeProfile(comp, "oep", endDay = "2026-12-10", zoneId = testZone)
        val abExt = findSubAbility(profExt, "ab_case_analysis")!!
        assertEquals(1, abExt.getInt("observation_count"))
        assertEquals("", abExt.getString("confirmed_level"))

        // 未测维度必须为 JSONObject.NULL，且 < 3 个有效轴时 use_list_fallback=true
        assertSame(JSONObject.NULL, findDimension(profExt, "dim_model")!!.get("score"))
        assertSame(JSONObject.NULL, findDimension(profExt, "dim_calc")!!.get("score"))
        assertSame(JSONObject.NULL, findSubAbility(profExt, "ab_func_modeling")!!.get("score"))
        assertEquals(1, profExt.getInt("valid_axes_count"))
        assertTrue(profExt.getBoolean("use_list_fallback"))

        // 同日第 2 个不同情境（即使标为 review）也不能跨天确认 V 级，只能停留在 IV 级
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_same_day_rev",
                questionId = "q_same_day",
                abilityId = "ab_case_analysis",
                dimensionId = "dim_logic",
                effectiveMode = "review",
                passed = true,
                contextTag = "ctx_second_same_day",
                submittedDay = "2026-12-10",
                submittedAt = epochMs(2026, 12, 10, 15, 0),
                targetLevel = "V",
            ),
        )
        val profSameDay = CompetencyEvidence.computeProfile(comp, "oep", endDay = "2026-12-10", zoneId = testZone)
        assertEquals("IV", findSubAbility(profSameDay, "ab_case_analysis")!!.getString("confirmed_level"))

        // 隔日 effective_mode=="review" 通过 -> 确认 V 级
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_next_day_rev",
                questionId = "q_next_day",
                abilityId = "ab_case_analysis",
                dimensionId = "dim_logic",
                effectiveMode = "review",
                passed = true,
                contextTag = "ctx_delayed_review",
                submittedDay = "2026-12-12",
                submittedAt = epochMs(2026, 12, 12, 11, 0),
                targetLevel = "V",
            ),
        )
        val profV = CompetencyEvidence.computeProfile(comp, "oep", endDay = "2026-12-12", zoneId = testZone)
        val abV = findSubAbility(profV, "ab_case_analysis")!!
        assertEquals("V", abV.getString("confirmed_level"))
        assertEquals("已确认", abV.getString("status"))

        // 确认后连续 2 次独立失误 -> 状态转为「待复验」，但保留原有已确认等级 V
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_fail_1", questionId = "q_fail_1", abilityId = "ab_case_analysis",
                dimensionId = "dim_logic", passed = false, cause = "漏端点",
                contextTag = "ctx_f1", submittedDay = "2026-12-13", submittedAt = epochMs(2026, 12, 13, 10, 0),
                targetLevel = "V",
            ),
        )
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_fail_2", questionId = "q_fail_2", abilityId = "ab_case_analysis",
                dimensionId = "dim_logic", passed = false, cause = "符号错",
                contextTag = "ctx_f2", submittedDay = "2026-12-14", submittedAt = epochMs(2026, 12, 14, 10, 0),
                targetLevel = "V",
            ),
        )
        val profAfterFail = CompetencyEvidence.computeProfile(comp, "oep", endDay = "2026-12-14", zoneId = testZone)
        val abAfterFail = findSubAbility(profAfterFail, "ab_case_analysis")!!
        assertEquals("待复验", abAfterFail.getString("status"))
        assertEquals("V", abAfterFail.getString("confirmed_level"))
        assertEquals(2, abAfterFail.getInt("trailing_failures"))
    }

    @Test
    fun crossMidnightActiveSpanSplitAndDurationMissing() {
        val start = epochMs(2026, 12, 10, 23, 30)
        val end = epochMs(2026, 12, 11, 0, 45)
        val spans = JSONArray().put(JSONArray().put(start).put(end))
        val split = CompetencyEvidence.splitActiveSpansByDay(spans, testZone)
        assertEquals(mapOf("2026-12-10" to 30L * 60_000L, "2026-12-11" to 45L * 60_000L), split)

        val comp = CompetencyEvidence.ensureComp(JSONObject())
        val ses = CompetencyEvidence.newSession(courseId = "oep", startedAtMs = start, id = "ses_mid")
        CompetencyEvidence.recordActiveSpan(ses, start, end)
        comp.getJSONObject("sessions").put("ses_mid", ses)

        val ovBoth = LearningReport.computeOverview(
            comp, "oep", "custom", "2026-12-10", "2026-12-11", zoneId = testZone,
        )
        assertEquals(75L * 60_000L, ovBoth.getLong("active_duration_ms"))
        val daily = ovBoth.getJSONArray("daily_volume")
        assertEquals(2, daily.length())
        assertEquals("2026-12-10", daily.getJSONObject(0).getString("day"))
        assertEquals(30L * 60_000L, daily.getJSONObject(0).getLong("active_duration_ms"))
        assertEquals("2026-12-11", daily.getJSONObject(1).getString("day"))
        assertEquals(45L * 60_000L, daily.getJSONObject(1).getLong("active_duration_ms"))

        // 有作答证据但无 active_spans -> duration_missing=true
        val compMissing = CompetencyEvidence.ensureComp(JSONObject())
        CompetencyEvidence.upsertEvidence(compMissing, makeEvidence(id = "ev_no_span", questionId = "q_no_span"))
        val ovMissing = LearningReport.computeOverview(
            compMissing, "oep", "custom", "2026-12-10", "2026-12-10", zoneId = testZone,
        )
        assertEquals(1, ovMissing.getInt("completed_questions"))
        assertEquals(0L, ovMissing.getLong("active_duration_ms"))
        assertTrue(ovMissing.getBoolean("duration_missing"))
    }

    @Test
    fun singleQuestionHintConversionDiagnosisBudgetFrameworkDiffAndLegacyArchive() {
        // 1. 单题转练习不改变整个会话 mode=="independent"
        val ses = CompetencyEvidence.newSession(courseId = "oep", mode = "independent", id = "ses_ind")
        ses.put("current_question", JSONObject().put("id", "q1").put("converted_to_practice", false))
        ses.put("question_ids", JSONArray().put("q1").put("q2"))
        assertTrue(CompetencyEvidence.convertQuestionToPractice(ses, "q1"))
        assertEquals("independent", ses.getString("mode"))
        assertTrue(ses.getJSONObject("current_question").getBoolean("converted_to_practice"))
        val converted = ses.getJSONArray("converted_question_ids").strings()
        assertEquals(listOf("q1"), converted)
        assertFalse("q2" in converted)

        // 2. diagnosis 范围优先未测能力，到达 budget_questions 时停止
        val fw = CompetencyFramework.buildPilot("oep")
        val evObj = JSONObject()
        val diagSes = CompetencyEvidence.newSession(
            courseId = "oep", scope = "diagnosis", budgetQuestions = 2, id = "ses_diag",
        )
        // 预先将除 ab_transform 外的所有能力标记为已测
        val measured = listOf("ab_case_analysis", "ab_proof_chain", "ab_func_modeling", "ab_symbolic_calc", "ab_boundary_check")
        measured.forEachIndexed { idx, aid ->
            evObj.put(
                "ev_m_$idx",
                makeEvidence(id = "ev_m_$idx", questionId = "q_m_$idx", abilityId = aid),
            )
        }
        val next = LearningReport.decideNextItem(fw, evObj, diagSes, todayDay = "2026-12-10")
        assertFalse(next.getBoolean("should_stop"))
        assertEquals("ab_transform", next.getString("ability_id"))

        diagSes.put("question_ids", JSONArray().put("q_d1").put("q_d2"))
        val stopped = LearningReport.decideNextItem(fw, evObj, diagSes, todayDay = "2026-12-10")
        assertTrue(stopped.getBoolean("should_stop"))
        assertTrue(stopped.getString("stop_reason").isNotBlank())

        // 3. diffAndBump 保留未变更同名子能力 ID 并递增版本
        val revised = JSONObject(fw.toString())
        val firstDim = revised.getJSONArray("dimensions").getJSONObject(0)
        val firstSub = firstDim.getJSONArray("sub_abilities").getJSONObject(0)
        val oldId = firstSub.getString("id")
        firstSub.put("id", "ab_case_analysis_renamed")
        val bumped = CompetencyFramework.diffAndBump(fw, revised)
        assertEquals(2, bumped.getInt("version"))
        assertEquals(1, bumped.getJSONArray("diff_log").length())
        val (_, found) = CompetencyFramework.findAbility(bumped, oldId)
        assertNotNull(found)
        assertEquals(
            oldId,
            bumped.getJSONArray("diff_log").getJSONObject(0).getJSONArray("preserved_ids").getString(0),
        )

        // 4. generateWithModel 失败时保留旧框架
        val (kept, genErr) = CompetencyFramework.generateWithModel(
            courseId = "oep",
            outlineText = "函数与导数",
            oldFw = fw,
            chat = { _, _ -> throw IllegalStateException("model down") },
        )
        assertTrue(genErr.contains("model down"))
        assertNotNull(kept)
        assertEquals(fw.toString(), kept!!.toString())

        // 5. migrateLegacyRecords 只读归档到 legacy_archive 且 0 伪造证据
        val legacyComp = CompetencyEvidence.ensureComp(JSONObject())
        val legacyLessons = JSONObject().put(
            "M01",
            JSONObject().put(
                "lessons",
                JSONObject()
                    .put("L1", JSONObject().put("status", "done"))
                    .put("L2", JSONObject().put("status", "in_progress")),
            ),
        )
        val archivedCount = CompetencyEvidence.migrateLegacyRecords(legacyComp, "oep", legacyLessons)
        assertEquals(2, archivedCount)
        assertEquals(0, legacyComp.getJSONObject("evidence").length())
        val archEntry = legacyComp.getJSONObject("legacy_archive").getJSONObject("oep")
        assertTrue(archEntry.getBoolean("read_only"))
        assertEquals(2, archEntry.getInt("record_count"))
    }

    @Test
    fun phaseTwoToFiveValidationStrictCandidatesGuidanceAndNoFallback() {
        val fw = CompetencyFramework.buildPilot("oep")

        // 1. 富字段校验：完整试点通过；缺失 observable_behaviors/assessment_methods/typical_mistakes 时被拒
        val (richOk, richErrs) = CompetencyFramework.validate(fw, requireRichFields = true)
        assertTrue("试点应包含完整富字段: $richErrs", richOk)

        val missingRich = JSONObject(fw.toString())
        val firstAb = missingRich.getJSONArray("dimensions").getJSONObject(0)
            .getJSONArray("sub_abilities").getJSONObject(0)
        firstAb.remove("observable_behaviors")
        firstAb.remove("assessment_methods")
        firstAb.remove("typical_mistakes")
        val (missOk, missErrs) = CompetencyFramework.validate(missingRich, requireRichFields = true)
        assertFalse(missOk)
        assertTrue(missErrs.any { it.contains("observable_behaviors") })
        assertTrue(missErrs.any { it.contains("assessment_methods") })
        assertTrue(missErrs.any { it.contains("typical_mistakes") })

        // 2. 反大纲照搬校验：>= 3 个子能力且 >= 50% 命中 forbiddenTitles 时失败
        val allNames = mutableListOf<String>()
        fw.getJSONArray("dimensions").objects().forEach { d ->
            d.getJSONArray("sub_abilities").objects().forEach { ab ->
                allNames.add(ab.getString("name"))
            }
        }
        val forbiddenHalf = allNames.take((allNames.size + 1) / 2).map { "  ${it.lowercase()}  " }.toSet()
        val (copyOk, copyErrs) = CompetencyFramework.validate(fw, forbiddenTitles = forbiddenHalf)
        assertFalse(copyOk)
        assertTrue(copyErrs.any { it.contains("重合") })

        // generateWithModel 命中反照搬校验时保留旧框架
        val (keptOnCopy, copyGenErr) = CompetencyFramework.generateWithModel(
            courseId = "oep",
            outlineText = "函数",
            oldFw = fw,
            chat = { _, _ -> fw.toString() },
            forbiddenTitles = forbiddenHalf,
        )
        assertTrue(copyGenErr.contains("未通过"))
        assertEquals(fw.toString(), keptOnCopy!!.toString())

        // 3. candidateAbilities strict=true 严格匹配 chapter_id，不填充无关子能力
        val strictM04 = CompetencyFramework.candidateAbilities(fw, "M04", limit = 12, strict = true).objects()
        val strictM04Ids = strictM04.map { it.getString("id") }.toSet()
        assertEquals(setOf("ab_case_analysis", "ab_transform", "ab_boundary_check"), strictM04Ids)
        assertFalse("ab_proof_chain" in strictM04Ids)
        assertTrue(CompetencyFramework.candidateAbilities(fw, "M99_UNKNOWN", limit = 12, strict = true).length() == 0)
        assertTrue(CompetencyFramework.candidateAbilities(fw, "M99_UNKNOWN", limit = 12, strict = false).length() > 0)

        // 4. 无已保存框架时 computeProfile 不回退试点，buildTeachingGuidance 返回空串
        val emptyComp = CompetencyEvidence.ensureComp(JSONObject())
        val noFwProfile = CompetencyEvidence.computeProfile(emptyComp, "oep", zoneId = testZone)
        assertTrue(noFwProfile.getBoolean("framework_missing"))
        assertEquals(0, noFwProfile.getJSONArray("dimensions").length())
        assertEquals("", LearningReport.buildTeachingGuidance(emptyComp, "oep", "M01"))

        // 5. 跨章证据聚合与教学提示（0 模型调用）
        val comp = CompetencyEvidence.ensureComp(JSONObject())
        comp.getJSONObject("frameworks").put("oep", fw)
        // 无证据时教学提示为空
        assertEquals("", LearningReport.buildTeachingGuidance(comp, "oep", "M01"))

        // 在 M01 / M02 写入 ab_func_modeling 两个不同情境独立通过（目标 III 级） -> 强项
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_s1", questionId = "q_s1", chapterId = "M01",
                abilityId = "ab_func_modeling", dimensionId = "dim_model",
                passed = true, contextTag = "ctx_s1", targetLevel = "III",
                submittedDay = "2026-12-10", submittedAt = epochMs(2026, 12, 10, 9, 0),
            ),
        )
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_s2", questionId = "q_s2", chapterId = "M02",
                abilityId = "ab_func_modeling", dimensionId = "dim_model",
                passed = true, contextTag = "ctx_s2", targetLevel = "III",
                submittedDay = "2026-12-11", submittedAt = epochMs(2026, 12, 11, 9, 0),
            ),
        )
        // 在 M03 写入 ab_transform 失败（属于 M02/M03/M04 跨章关联能力）
        CompetencyEvidence.upsertEvidence(
            comp,
            makeEvidence(
                id = "ev_w1", questionId = "q_w1", chapterId = "M03",
                abilityId = "ab_transform", dimensionId = "dim_model",
                passed = false, cause = "换元范围遗漏", contextTag = "ctx_w1", targetLevel = "III",
                submittedDay = "2026-12-12", submittedAt = epochMs(2026, 12, 12, 10, 0),
            ),
        )

        val crossProfile = CompetencyEvidence.computeProfile(comp, "oep", chapterId = "", zoneId = testZone)
        assertEquals("III", findSubAbility(crossProfile, "ab_func_modeling")!!.getString("confirmed_level"))
        assertEquals(1, findSubAbility(crossProfile, "ab_transform")!!.getInt("observation_count"))

        val guidance = LearningReport.buildTeachingGuidance(comp, "oep", chapterId = "M02", asOfDay = "2026-12-12")
        assertTrue(guidance.contains("函数性质与图像分析"))
        assertTrue(guidance.contains("已确认 III 级"))
        assertTrue(guidance.contains("等价转化与换元消参"))
        assertTrue(guidance.contains("换元范围遗漏"))
        assertTrue(guidance.contains("本章节关联"))
    }

    @Test
    fun errorTaxonomyAndStagnationDetectionWork() {
        assertEquals("概念误解", LearningReport.normalizeErrorCause("概念理解错误"))
        assertEquals("建模困难", LearningReport.normalizeErrorCause("方法选择错误"))
        assertEquals("运算失误", LearningReport.normalizeErrorCause("计算错误"))
        assertEquals("知识迁移失败", LearningReport.normalizeErrorCause("知识迁移失败"))
        assertEquals("时间压力失误", LearningReport.normalizeErrorCause("时间不够"))

        val comp = CompetencyEvidence.ensureComp(JSONObject())
        val causes = listOf("方法选择错误", "方法选错", "选错方法", "计算错误", "运算失误", "")
        val base = epochMs(2026, 12, 20, 10, 0)
        causes.forEachIndexed { idx, c ->
            CompetencyEvidence.upsertEvidence(
                comp,
                makeEvidence(
                    id = "st_ev_$idx", questionId = "st_q_$idx", chapterId = "M01",
                    abilityId = "ab_test", dimensionId = "dim_test",
                    passed = idx == 5, cause = c, hintCount = if (idx < 4) 1 else 0,
                    contextTag = "ctx_st_$idx", targetLevel = "III",
                    submittedDay = "2026-12-20", submittedAt = base + idx * 60_000L,
                ),
            )
        }
        val ov = LearningReport.computeOverview(comp, courseId = "oep", preset = "custom", startDay = "2026-12-20", endDay = "2026-12-20", zoneId = testZone)
        val cc = ov.getJSONArray("common_causes")
        assertEquals("建模困难", cc.getJSONObject(0).getString("cause"))
        assertEquals(3, cc.getJSONObject(0).getInt("count"))
        assertEquals(60.0, cc.getJSONObject(0).getDouble("share_pct"), 0.01)
        assertTrue(cc.getJSONObject(0).getString("action").isNotEmpty())
        val stagKinds = (0 until ov.getJSONArray("stagnation_alerts").length())
            .map { ov.getJSONArray("stagnation_alerts").getJSONObject(it).getString("kind") }.toSet()
        assertTrue("repeated_cause" in stagKinds && "low_pass_plateau" in stagKinds && "hint_dependency" in stagKinds)
        assertEquals("建模困难", ov.getJSONObject("error_cause_summary").getString("top_cause"))
    }

    @Test
    fun stage5LearningAnalyticsParity() {
        val base = epochMs(2026, 12, 18, 9, 0)
        val comp = CompetencyEvidence.ensureComp(JSONObject())
        fun add(id: String, qid: String, aid: String, ctx: String, diff: Int, hint: Int, passed: Boolean, strat: String, day: String, ts: Long, ms: Long = 0L) {
            val ev = makeEvidence(id = id, questionId = qid, chapterId = "M01", abilityId = aid, dimensionId = "d1",
                passed = passed, hintCount = hint, contextTag = ctx, targetLevel = "III", submittedDay = day, submittedAt = ts)
                .put("difficulty", diff).put("teaching_strategy", strat)
            if (ms > 0L) ev.put("answer_ms", ms)
            CompetencyEvidence.upsertEvidence(comp, ev)
        }
        add("e1", "q_dup", "ab_1", "c1", 50, 1, false, "counterexample_first", "2026-12-18", base, 60_000L)
        add("e2", "q_dup", "ab_1", "c1", 50, 0, true, "counterexample_first", "2026-12-19", base + 86_400_000L, 40_000L)
        add("e3", "q_dup", "ab_1", "c2", 50, 0, true, "counterexample_first", "2026-12-20", base + 172_800_000L, 30_000L)
        add("e4", "q4", "ab_2", "c3", 60, 0, true, "counterexample_first", "2026-12-20", base + 180_000_000L, 50_000L)
        add("e5", "q5", "ab_2", "c4", 60, 0, true, "counterexample_first", "2026-12-20", base + 181_000_000L, 50_000L)
        for (i in 0 until 5) {
            add("w$i", "wq$i", "ab_3", "wc$i", 60, if (i >= 2) 1 else 0, i < 2, "worked_example", "2026-12-20", base + 190_000_000L + i * 1000L)
        }
        val rows = comp.getJSONObject("evidence").let { obj -> obj.keys().asSequence().map { obj.getJSONObject(it) }.toList() }
        val vel = LearningAnalytics.computeLearningVelocity(rows, "oep")
        assertEquals(LearningAnalytics.VELOCITY_BENCHMARK_NOTE, vel.getString("benchmark_note"))
        val strat = LearningAnalytics.computeStrategyEffectiveness(rows, "oep", 5)
        assertEquals("counterexample_first", strat.getJSONObject("recommended").getString("strategy"))
        assertEquals(40.0, strat.getJSONObject("recommended").getDouble("margin_pp"), 0.1)
        val calib = LearningAnalytics.calibrateDifficulty(rows, "oep", 3)
        assertEquals(1, calib.getInt("calibrated_count"))
        val vp = LearningAnalytics.buildIsomorphicVariantPrompt(JSONObject().put("stem", "原题").put("difficulty", 60), "方法选择错误", 10)
        assertTrue(vp.contains("建模困难") && vp.contains("目标难度：70"))
        val pace = LearningAnalytics.analyzeExamPacing(listOf(
            JSONObject().put("id", "p1").put("question_type", "choice").put("actual_sec", 240).put("passed", true),
            JSONObject().put("id", "p2").put("question_type", "choice").put("actual_sec", 30).put("passed", false),
        ), 4.0, "oep")
        assertEquals(1, pace.getJSONArray("over_budget_items").length())
        assertEquals(1, pace.getJSONArray("rushed_items").length())
        assertEquals("counterexample_first", comp.getJSONObject("evidence").getJSONObject("e1").getString("teaching_strategy"))
        assertEquals(60_000L, comp.getJSONObject("evidence").getJSONObject("e1").getLong("answer_ms"))
    }
}
