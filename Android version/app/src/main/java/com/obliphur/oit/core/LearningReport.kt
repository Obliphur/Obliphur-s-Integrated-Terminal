package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.util.UUID
import kotlin.math.abs
import kotlin.math.roundToLong

/** 学习报告周期解析、总览统计、单次模型点评、报告对比与智能出题决策。 */
object LearningReport {
    private fun round1(v: Double): Double = (v * 10.0).roundToLong() / 10.0
    private fun round4(v: Double): Double = (v * 10000.0).roundToLong() / 10000.0

    private fun newId(prefix: String): String =
        "${prefix}_${UUID.randomUUID().toString().replace("-", "").take(12)}"

    private fun parseDateOrNull(raw: String): LocalDate? =
        if (raw.isBlank()) null else runCatching { LocalDate.parse(raw.trim()) }.getOrNull()

    private fun bucketFor(value: Int): String = when {
        value < 30 -> "0-29"
        value < 50 -> "30-49"
        value < 70 -> "50-69"
        value < 90 -> "70-89"
        else -> "90-100"
    }

    private fun emptyBuckets(): JSONObject = JSONObject()
        .put("0-29", 0)
        .put("30-49", 0)
        .put("50-69", 0)
        .put("70-89", 0)
        .put("90-100", 0)

    private fun isAssistedEvidence(ev: JSONObject): Boolean =
        ev.optBoolean("assisted", false) ||
            ev.optBoolean("converted_to_practice", false) ||
            ev.optString("effective_mode") == "practice"

    /** 解析统计区间与等长上期区间（session / today / 7d / 30d / custom）。 */
    fun resolvePeriod(
        preset: String,
        startDay: String = "",
        endDay: String = "",
        today: LocalDate = LocalDate.now(),
    ): Map<String, String> {
        val norm = preset.trim().lowercase().ifEmpty { "7d" }
        val (s, e) = when (norm) {
            "today" -> today to today
            "7d" -> today.minusDays(6) to today
            "30d" -> today.minusDays(29) to today
            "custom" -> {
                val pStart = parseDateOrNull(startDay) ?: today.minusDays(6)
                val pEnd = parseDateOrNull(endDay) ?: today
                if (pStart.isAfter(pEnd)) pEnd to pStart else pStart to pEnd
            }
            "session" -> {
                val pStart = parseDateOrNull(startDay) ?: today
                val pEnd = parseDateOrNull(endDay) ?: pStart
                if (pStart.isAfter(pEnd)) pEnd to pStart else pStart to pEnd
            }
            else -> today.minusDays(6) to today
        }
        val days = ChronoUnit.DAYS.between(s, e) + 1L
        val prevEnd = s.minusDays(1)
        val prevStart = prevEnd.minusDays(days - 1L)
        return mapOf(
            "preset" to norm,
            "start_day" to s.toString(),
            "end_day" to e.toString(),
            "prev_start_day" to prevStart.toString(),
            "prev_end_day" to prevEnd.toString(),
        )
    }

    private data class WindowStats(
        val completedQuestions: Int,
        val independentQuestions: Int,
        val assistedQuestions: Int,
        val independentPartPassed: Int,
        val independentPartTotal: Int,
        val independentPartRate: Double?,
        val hintUsedQuestions: Int,
        val hintUsageRate: Double?,
        val reviewPartPassed: Int,
        val reviewPartTotal: Int,
        val reviewPartRate: Double?,
        val activeDurationMs: Long,
        val durationMissing: Boolean,
        val bySubjectDuration: JSONObject,
        val dailyVolume: JSONArray,
        val difficultyDist: JSONObject,
        val noveltyDist: JSONObject,
        val commonCauses: JSONArray,
        val avgDifficulty: Double?,
        val avgNovelty: Double?,
        val subjectShare: Map<String, Double>,
        val validEvidence: List<JSONObject>,
    )

    private fun computeWindowStats(
        comp: JSONObject,
        courseId: String,
        startDay: String,
        endDay: String,
        sessionId: String,
        zoneId: ZoneId,
    ): WindowStats {
        CompetencyEvidence.ensureComp(comp)
        val evMap = comp.getJSONObject("evidence")
        val sesMap = comp.getJSONObject("sessions")
        val filterCourse = courseId.isNotBlank() && courseId != "all"

        val validEv = mutableListOf<JSONObject>()
        val evKeys = evMap.keys()
        while (evKeys.hasNext()) {
            val ev = evMap.optJSONObject(evKeys.next()) ?: continue
            if (ev.optBoolean("voided", false)) continue
            if (filterCourse && ev.optString("course_id") != courseId) continue
            if (sessionId.isNotBlank()) {
                if (ev.optString("session_id") != sessionId) continue
            } else {
                val day = ev.optString("submitted_day").trim().ifEmpty {
                    val ts = ev.optLong("submitted_at", 0L)
                    if (ts > 0L) CompetencyEvidence.localDayFromMs(ts, zoneId) else ""
                }
                if (startDay.isNotBlank() && day < startDay) continue
                if (endDay.isNotBlank() && day > endDay) continue
            }
            validEv.add(ev)
        }

        // 按唯一 question_id 聚合
        val byQuestion = linkedMapOf<String, MutableList<JSONObject>>()
        var indPartPassed = 0
        var indPartTotal = 0
        var revPartPassed = 0
        var revPartTotal = 0
        var diffSum = 0.0
        var novSum = 0.0
        val diffDist = emptyBuckets()
        val novDist = emptyBuckets()
        val causeCounts = mutableMapOf<String, Int>()
        val subjectCounts = mutableMapOf<String, Int>()
        val dailyQuestions = mutableMapOf<String, MutableSet<String>>()
        val dailyIndQuestions = mutableMapOf<String, MutableSet<String>>()
        val dailyAstQuestions = mutableMapOf<String, MutableSet<String>>()

        for (ev in validEv) {
            val qid = ev.optString("question_id").trim().ifEmpty { ev.optString("id") }
            byQuestion.getOrPut(qid) { mutableListOf() }.add(ev)

            val assisted = isAssistedEvidence(ev)
            val passed = ev.optBoolean("passed", false)
            if (!assisted) {
                indPartTotal += 1
                if (passed) indPartPassed += 1
            }
            if (ev.optString("effective_mode") == "review" && !assisted) {
                revPartTotal += 1
                if (passed) revPartPassed += 1
            }

            val diff = ev.optInt("difficulty", 50).coerceIn(0, 100)
            val nov = ev.optInt("novelty", 50).coerceIn(0, 100)
            diffSum += diff
            novSum += nov
            val db = bucketFor(diff)
            val nb = bucketFor(nov)
            diffDist.put(db, diffDist.optInt(db, 0) + 1)
            novDist.put(nb, novDist.optInt(nb, 0) + 1)

            if (!passed) {
                val c = ev.optString("cause").trim()
                if (c.isNotEmpty()) causeCounts[c] = (causeCounts[c] ?: 0) + 1
            }
            val cid = ev.optString("course_id").trim().ifEmpty { "unknown" }
            subjectCounts[cid] = (subjectCounts[cid] ?: 0) + 1
        }

        var indQuestions = 0
        var astQuestions = 0
        var hintQuestions = 0
        for ((qid, parts) in byQuestion) {
            val anyAst = parts.any { isAssistedEvidence(it) }
            if (anyAst) astQuestions += 1 else indQuestions += 1
            if (parts.any { it.optInt("hint_count", 0) > 0 }) hintQuestions += 1
            val day = parts.mapNotNull {
                val d = it.optString("submitted_day").trim()
                if (d.isNotEmpty()) d else if (it.optLong("submitted_at", 0L) > 0L) CompetencyEvidence.localDayFromMs(it.optLong("submitted_at"), zoneId) else null
            }.maxOrNull().orEmpty()
            if (day.isNotEmpty()) {
                dailyQuestions.getOrPut(day) { mutableSetOf() }.add(qid)
                if (anyAst) dailyAstQuestions.getOrPut(day) { mutableSetOf() }.add(qid)
                else dailyIndQuestions.getOrPut(day) { mutableSetOf() }.add(qid)
            }
        }

        // 统计跨零点拆分后的活跃作答时长
        var activeDurationMs = 0L
        val bySubjectDurMap = linkedMapOf<String, Long>()
        val dailyDurMap = mutableMapOf<String, Long>()
        val sesKeys = sesMap.keys()
        while (sesKeys.hasNext()) {
            val ses = sesMap.optJSONObject(sesKeys.next()) ?: continue
            val scid = ses.optString("course_id").trim()
            if (filterCourse && scid != courseId) continue
            if (sessionId.isNotBlank() && ses.optString("id") != sessionId) continue
            val spans = ses.optJSONArray("active_spans") ?: continue
            val byDay = CompetencyEvidence.splitActiveSpansByDay(spans, zoneId)
            for ((d, ms) in byDay) {
                if (sessionId.isBlank()) {
                    if (startDay.isNotBlank() && d < startDay) continue
                    if (endDay.isNotBlank() && d > endDay) continue
                }
                activeDurationMs += ms
                dailyDurMap[d] = (dailyDurMap[d] ?: 0L) + ms
                val k = scid.ifEmpty { "unknown" }
                bySubjectDurMap[k] = (bySubjectDurMap[k] ?: 0L) + ms
            }
        }

        val bySubjectDuration = JSONObject()
        bySubjectDurMap.toSortedMap().forEach { (k, v) -> bySubjectDuration.put(k, v) }

        val daysList = linkedSetOf<String>()
        val sDate = parseDateOrNull(startDay)
        val eDate = parseDateOrNull(endDay)
        if (sessionId.isBlank() && sDate != null && eDate != null && !sDate.isAfter(eDate)) {
            var cur: LocalDate = sDate
            while (!cur.isAfter(eDate) && daysList.size <= 366) {
                daysList.add(cur.toString())
                cur = cur.plusDays(1)
            }
        }
        daysList.addAll(dailyQuestions.keys)
        daysList.addAll(dailyDurMap.keys)

        val dailyVolume = JSONArray()
        for (d in daysList.sorted()) {
            dailyVolume.put(
                JSONObject()
                    .put("day", d)
                    .put("completed_questions", dailyQuestions[d]?.size ?: 0)
                    .put("independent_questions", dailyIndQuestions[d]?.size ?: 0)
                    .put("assisted_questions", dailyAstQuestions[d]?.size ?: 0)
                    .put("active_duration_ms", dailyDurMap[d] ?: 0L),
            )
        }

        val commonCauses = JSONArray()
        causeCounts.entries.sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy { it.key })
            .take(10)
            .forEach { (c, n) ->
                commonCauses.put(JSONObject().put("cause", c).put("count", n))
            }

        val completed = byQuestion.size
        val indRate = if (indPartTotal == 0) null else round4(indPartPassed.toDouble() / indPartTotal)
        val revRate = if (revPartTotal == 0) null else round4(revPartPassed.toDouble() / revPartTotal)
        val hintRate = if (completed == 0) null else round4(hintQuestions.toDouble() / completed)
        val avgDiff = if (validEv.isEmpty()) null else round1(diffSum / validEv.size)
        val avgNov = if (validEv.isEmpty()) null else round1(novSum / validEv.size)
        val totalSubj = subjectCounts.values.sum().toDouble()
        val subjectShare = if (totalSubj <= 0.0) emptyMap() else subjectCounts.mapValues { it.value / totalSubj }

        return WindowStats(
            completedQuestions = completed,
            independentQuestions = indQuestions,
            assistedQuestions = astQuestions,
            independentPartPassed = indPartPassed,
            independentPartTotal = indPartTotal,
            independentPartRate = indRate,
            hintUsedQuestions = hintQuestions,
            hintUsageRate = hintRate,
            reviewPartPassed = revPartPassed,
            reviewPartTotal = revPartTotal,
            reviewPartRate = revRate,
            activeDurationMs = activeDurationMs,
            durationMissing = completed > 0 && activeDurationMs == 0L,
            bySubjectDuration = bySubjectDuration,
            dailyVolume = dailyVolume,
            difficultyDist = diffDist,
            noveltyDist = novDist,
            commonCauses = commonCauses,
            avgDifficulty = avgDiff,
            avgNovelty = avgNov,
            subjectShare = subjectShare,
            validEvidence = validEv,
        )
    }

    private fun buildComparison(cur: WindowStats, prev: WindowStats, prevStart: String, prevEnd: String): JSONObject {
        val indDeltaPp: Any = if (cur.independentPartRate != null && prev.independentPartRate != null) {
            round1((cur.independentPartRate - prev.independentPartRate) * 100.0)
        } else {
            JSONObject.NULL
        }
        val revDeltaPp: Any = if (cur.reviewPartRate != null && prev.reviewPartRate != null) {
            round1((cur.reviewPartRate - prev.reviewPartRate) * 100.0)
        } else {
            JSONObject.NULL
        }
        val hintDeltaPp: Any = if (cur.hintUsageRate != null && prev.hintUsageRate != null) {
            round1((cur.hintUsageRate - prev.hintUsageRate) * 100.0)
        } else {
            JSONObject.NULL
        }

        val diffShift = cur.avgDifficulty != null && prev.avgDifficulty != null &&
            abs(cur.avgDifficulty - prev.avgDifficulty) >= 10.0
        val novShift = cur.avgNovelty != null && prev.avgNovelty != null &&
            abs(cur.avgNovelty - prev.avgNovelty) >= 10.0
        val allSubj = (cur.subjectShare.keys + prev.subjectShare.keys).distinct()
        val subjShift = allSubj.isNotEmpty() && cur.subjectShare.isNotEmpty() && prev.subjectShare.isNotEmpty() &&
            allSubj.any { abs((cur.subjectShare[it] ?: 0.0) - (prev.subjectShare[it] ?: 0.0)) >= 0.25 }
        val shifted = diffShift || novShift || subjShift
        val notice = if (shifted) "本期题目难度、新颖度或学科构成与上期差异较大，正确率变化仅供参考。" else ""

        return JSONObject()
            .put("prev_start_day", prevStart)
            .put("prev_end_day", prevEnd)
            .put("independent_rate_delta_pp", indDeltaPp)
            .put("review_rate_delta_pp", revDeltaPp)
            .put("hint_usage_delta_pp", hintDeltaPp)
            .put("completed_questions_delta", cur.completedQuestions - prev.completedQuestions)
            .put("active_duration_delta_ms", cur.activeDurationMs - prev.activeDurationMs)
            .put("composition_shifted", shifted)
            .put("neutral_notice", notice)
    }

    private fun statsToJson(st: WindowStats): JSONObject = JSONObject()
        .put("completed_questions", st.completedQuestions)
        .put("independent_questions", st.independentQuestions)
        .put("assisted_questions", st.assistedQuestions)
        .put("independent_part_passed", st.independentPartPassed)
        .put("independent_part_total", st.independentPartTotal)
        .put("independent_part_rate", st.independentPartRate ?: JSONObject.NULL)
        .put(
            "independent_part_rate_label",
            if (st.independentPartRate == null) "暂无独立检验" else "${round1(st.independentPartRate * 100.0)}%",
        )
        .put("hint_used_questions", st.hintUsedQuestions)
        .put("hint_usage_rate", st.hintUsageRate ?: JSONObject.NULL)
        .put("review_part_passed", st.reviewPartPassed)
        .put("review_part_total", st.reviewPartTotal)
        .put("review_part_rate", st.reviewPartRate ?: JSONObject.NULL)
        .put("active_duration_ms", st.activeDurationMs)
        .put("duration_missing", st.durationMissing)
        .put("by_subject_duration", st.bySubjectDuration)
        .put("daily_volume", st.dailyVolume)
        .put("difficulty_distribution", st.difficultyDist)
        .put("novelty_distribution", st.noveltyDist)
        .put("common_causes", st.commonCauses)
        .put("avg_difficulty", st.avgDifficulty ?: JSONObject.NULL)
        .put("avg_novelty", st.avgNovelty ?: JSONObject.NULL)

    /** 计算学习总览统计（与桌面端指标口径一致）。 */
    fun computeOverview(
        comp: JSONObject,
        courseId: String = "all",
        preset: String = "7d",
        startDay: String = "",
        endDay: String = "",
        sessionId: String = "",
        zoneId: ZoneId = ZoneId.systemDefault(),
    ): JSONObject {
        val period = resolvePeriod(preset, startDay, endDay)
        val sDay = period.getValue("start_day")
        val eDay = period.getValue("end_day")
        val pStart = period.getValue("prev_start_day")
        val pEnd = period.getValue("prev_end_day")

        val cur = computeWindowStats(comp, courseId, sDay, eDay, if (preset == "session") sessionId else "", zoneId)
        val prev = if (preset == "session" && sessionId.isNotBlank()) {
            computeWindowStats(comp, courseId, pStart, pEnd, "", zoneId)
        } else {
            computeWindowStats(comp, courseId, pStart, pEnd, "", zoneId)
        }

        return statsToJson(cur)
            .put("course_id", courseId.ifBlank { "all" })
            .put("preset", period.getValue("preset"))
            .put("start_day", sDay)
            .put("end_day", eDay)
            .put("session_id", sessionId)
            .put("comparison", buildComparison(cur, prev, pStart, pEnd))
    }

    private fun extractCommentaryJson(raw: String): JSONObject? {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return null
        val unfenced = if (trimmed.startsWith("```")) {
            val firstNl = trimmed.indexOf('\n')
            val body = if (firstNl >= 0) trimmed.substring(firstNl + 1) else trimmed.removePrefix("```")
            val endFence = body.lastIndexOf("```")
            if (endFence >= 0) body.substring(0, endFence).trim() else body.trim()
        } else {
            trimmed
        }
        val start = unfenced.indexOf('{')
        val end = unfenced.lastIndexOf('}')
        if (start < 0 || end <= start) return null
        return runCatching { JSONObject(unfenced.substring(start, end + 1)) }.getOrNull()
    }

    private fun defaultRecommendedTraining(courseId: String, stats: WindowStats): JSONObject = JSONObject()
        .put("course_id", courseId.ifBlank { "all" })
        .put("scope", "subject")
        .put("scope_ids", JSONArray())
        .put("ability_ids", JSONArray())
        .put("difficulty_range", JSONArray().put(30).put(70))
        .put("novelty_range", JSONArray().put(20).put(60))
        .put("mode", if (stats.independentPartTotal == 0) "independent" else "smart")
        .put("reason", if (stats.independentPartTotal == 0) "补充独立检验样本以确认当前能力等级。" else "结合近期失误与薄弱项进行针对性复验。")

    /** 生成或复用老师点评报告：已有报告不重复请求，0 有效记录不调用模型，失败不重试且保留旧数据。 */
    fun generateCommentary(
        comp: JSONObject,
        courseId: String,
        reportType: String,
        startDay: String,
        endDay: String,
        sessionId: String = "",
        focusQuestion: String = "",
        teacherStyle: String = "",
        forceRegenerate: Boolean = false,
        chat: ((String, String) -> String)? = null,
    ): Triple<JSONObject?, Boolean, String> {
        CompetencyEvidence.ensureComp(comp)
        val normCourse = courseId.ifBlank { "all" }
        val repMap = comp.getJSONObject("reports")

        if (!forceRegenerate) {
            val keys = repMap.keys()
            while (keys.hasNext()) {
                val rep = repMap.optJSONObject(keys.next()) ?: continue
                if (rep.optString("course_id") == normCourse &&
                    rep.optString("report_type") == reportType &&
                    rep.optString("start_day") == startDay &&
                    rep.optString("end_day") == endDay &&
                    rep.optString("session_id") == sessionId &&
                    rep.optString("focus_question") == focusQuestion
                ) {
                    return Triple(rep, false, "")
                }
            }
        }

        val stats = computeWindowStats(comp, normCourse, startDay, endDay, sessionId, ZoneId.systemDefault())
        if (stats.validEvidence.isEmpty()) {
            return Triple(null, false, "当前区间暂无有效作答记录，无法生成点评。")
        }
        if (chat == null) {
            return Triple(null, false, "未配置模型调用通道。")
        }

        val fwVersions = JSONObject()
        val fwMap = comp.getJSONObject("frameworks")
        if (normCourse == "all") {
            fwMap.keys().forEach { cid ->
                fwVersions.put(cid, fwMap.optJSONObject(cid)?.optInt("version", 1) ?: 1)
            }
        } else {
            fwVersions.put(normCourse, fwMap.optJSONObject(normCourse)?.optInt("version", 1) ?: 1)
        }

        val citedIds = JSONArray()
        val citedRevs = JSONObject()
        for (ev in stats.validEvidence) {
            val eid = ev.optString("id")
            if (eid.isBlank()) continue
            citedIds.put(eid)
            citedRevs.put(eid, ev.optLong("rev", 1L))
        }

        val compactPayload = JSONObject()
            .put("course_id", normCourse)
            .put("report_type", reportType)
            .put("start_day", startDay)
            .put("end_day", endDay)
            .put("session_id", sessionId)
            .put("focus_question", focusQuestion)
            .put("teacher_style", teacherStyle)
            .put("stats", statsToJson(stats))
            .put("cited_evidence_ids", citedIds)
            .put("framework_version", fwVersions)

        val system = """
            你是耐心严谨的学习教练。请依据给定统计数据输出中文学习报告点评，仅返回一个 JSON 对象：
            {"progress":"...","issues":"...","suggestion":"...","full_text":"...",
             "recommended_training":{"course_id":"...","scope":"chapter|chapters|subject|ability|diagnosis",
             "scope_ids":[],"ability_ids":[],"difficulty_range":[20,80],"novelty_range":[20,80],"mode":"smart|practice|independent","reason":"..."}}
            禁止捏造未出现在统计数据中的成绩或结论。
        """.trimIndent()

        val raw = try {
            chat(system, compactPayload.toString())
        } catch (e: Exception) {
            return Triple(null, false, "生成点评失败：${e.message ?: e.javaClass.simpleName}")
        }
        if (raw.isBlank()) {
            return Triple(null, false, "生成点评失败：模型返回为空。")
        }

        val parsed = extractCommentaryJson(raw)
        val commentary = if (parsed != null) {
            val tc = parsed.optJSONObject("teacher_commentary") ?: parsed
            val progress = tc.optString("progress").trim()
            val issues = tc.optString("issues").trim()
            val suggestion = tc.optString("suggestion").trim()
            val fullText = tc.optString("full_text").trim().ifEmpty {
                listOf(progress, issues, suggestion).filter { it.isNotEmpty() }.joinToString("\n\n").ifEmpty { raw.trim() }
            }
            JSONObject()
                .put("progress", progress)
                .put("issues", issues)
                .put("suggestion", suggestion)
                .put("full_text", fullText)
        } else {
            JSONObject()
                .put("progress", "")
                .put("issues", "")
                .put("suggestion", "")
                .put("full_text", raw.trim())
        }

        val recRaw = parsed?.optJSONObject("recommended_training")
        val recommendedTraining = if (recRaw != null) {
            JSONObject()
                .put("course_id", recRaw.optString("course_id").ifBlank { normCourse })
                .put("scope", recRaw.optString("scope").ifBlank { "subject" })
                .put("scope_ids", recRaw.optJSONArray("scope_ids") ?: JSONArray())
                .put("ability_ids", recRaw.optJSONArray("ability_ids") ?: JSONArray())
                .put("difficulty_range", recRaw.optJSONArray("difficulty_range") ?: JSONArray().put(30).put(70))
                .put("novelty_range", recRaw.optJSONArray("novelty_range") ?: JSONArray().put(20).put(60))
                .put("mode", recRaw.optString("mode").ifBlank { "smart" })
                .put("reason", recRaw.optString("reason"))
        } else {
            defaultRecommendedTraining(normCourse, stats)
        }

        val report = JSONObject()
            .put("id", newId("rep"))
            .put("course_id", normCourse)
            .put("report_type", reportType)
            .put("start_day", startDay)
            .put("end_day", endDay)
            .put("session_id", sessionId)
            .put("focus_question", focusQuestion)
            .put("stats_snapshot", statsToJson(stats))
            .put("teacher_commentary", commentary)
            .put("recommended_training", recommendedTraining)
            .put("cited_evidence_ids", citedIds)
            .put("cited_evidence_revs", citedRevs)
            .put("framework_version", fwVersions)
            .put("created_at", LocalDateTime.now().withNano(0).toString())
            .put("stale_by_regrade", false)

        repMap.put(report.getString("id"), report)
        return Triple(report, true, "")
    }

    /** 按条件筛选并按创建时间倒序排列报告列表。 */
    fun listReports(
        comp: JSONObject,
        courseId: String = "all",
        reportType: String = "",
        startDay: String = "",
        endDay: String = "",
    ): JSONArray {
        CompetencyEvidence.ensureComp(comp)
        val repMap = comp.getJSONObject("reports")
        val list = mutableListOf<JSONObject>()
        val keys = repMap.keys()
        while (keys.hasNext()) {
            val rep = repMap.optJSONObject(keys.next()) ?: continue
            if (courseId.isNotBlank() && courseId != "all" && rep.optString("course_id") != courseId) continue
            if (reportType.isNotBlank() && rep.optString("report_type") != reportType) continue
            if (startDay.isNotBlank() && rep.optString("end_day") < startDay) continue
            if (endDay.isNotBlank() && rep.optString("start_day") > endDay) continue
            list.add(rep)
        }
        list.sortByDescending { it.optString("created_at") }
        return JSONArray(list)
    }

    /** 对比两份报告的统计快照（B 相对于 A）。 */
    fun compareReports(reportA: JSONObject, reportB: JSONObject): JSONObject {
        val sa = reportA.optJSONObject("stats_snapshot") ?: JSONObject()
        val sb = reportB.optJSONObject("stats_snapshot") ?: JSONObject()

        fun rateDeltaPp(key: String): Any =
            if (!sa.isNull(key) && !sb.isNull(key) && sa.has(key) && sb.has(key)) {
                round1((sb.optDouble(key) - sa.optDouble(key)) * 100.0)
            } else {
                JSONObject.NULL
            }

        val diffShift = !sa.isNull("avg_difficulty") && !sb.isNull("avg_difficulty") &&
            sa.has("avg_difficulty") && sb.has("avg_difficulty") &&
            abs(sb.optDouble("avg_difficulty") - sa.optDouble("avg_difficulty")) >= 10.0
        val novShift = !sa.isNull("avg_novelty") && !sb.isNull("avg_novelty") &&
            sa.has("avg_novelty") && sb.has("avg_novelty") &&
            abs(sb.optDouble("avg_novelty") - sa.optDouble("avg_novelty")) >= 10.0
        val shifted = diffShift || novShift

        return JSONObject()
            .put("report_a_id", reportA.optString("id"))
            .put("report_b_id", reportB.optString("id"))
            .put("independent_rate_delta_pp", rateDeltaPp("independent_part_rate"))
            .put("review_rate_delta_pp", rateDeltaPp("review_part_rate"))
            .put("hint_usage_delta_pp", rateDeltaPp("hint_usage_rate"))
            .put("completed_questions_delta", sb.optInt("completed_questions", 0) - sa.optInt("completed_questions", 0))
            .put("active_duration_delta_ms", sb.optLong("active_duration_ms", 0L) - sa.optLong("active_duration_ms", 0L))
            .put("composition_shifted", shifted)
            .put("neutral_notice", if (shifted) "两份报告的题目难度或新颖度构成存在明显差异，正确率变化仅供参考。" else "")
    }

    /** 根据当前能力框架、证据与会话配置决定下一题目标或预算终止。 */
    fun decideNextItem(
        fw: JSONObject,
        evidence: JSONObject,
        session: JSONObject,
        todayDay: String = LocalDate.now().toString(),
    ): JSONObject {
        val courseId = fw.optString("course_id")
        val mode = session.optString("mode", "smart").ifBlank { "smart" }
        val scope = session.optString("scope", "subject").ifBlank { "subject" }
        val scopeIds = session.optJSONArray("scope_ids")?.strings().orEmpty().filter { it.isNotBlank() }.toSet()
        val qIds = session.optJSONArray("question_ids")?.strings().orEmpty()
        val budgetQ = session.optInt("budget_questions", 0)
        val budgetMin = session.optInt("budget_minutes", 0)
        val qType = session.optString("question_type", "auto").ifBlank { "auto" }

        val diffArr = session.optJSONArray("difficulty_range")
        val diffMid = if (diffArr != null && diffArr.length() >= 2) {
            ((diffArr.optInt(0, 20) + diffArr.optInt(1, 80)) / 2).coerceIn(0, 100)
        } else 50
        val novArr = session.optJSONArray("novelty_range")
        val novMid = if (novArr != null && novArr.length() >= 2) {
            ((novArr.optInt(0, 20) + novArr.optInt(1, 80)) / 2).coerceIn(0, 100)
        } else 50

        if (budgetQ > 0 && qIds.size >= budgetQ) {
            return JSONObject()
                .put("should_stop", true)
                .put("stop_reason", "已达到本次题量预算。")
                .put("course_id", courseId)
                .put("mode", mode)
        }
        if (budgetMin > 0) {
            val spans = session.optJSONArray("active_spans") ?: JSONArray()
            var totalMs = 0L
            for (i in 0 until spans.length()) {
                val p = spans.optJSONArray(i) ?: continue
                val s = p.optLong(0, 0L)
                val e = p.optLong(1, 0L)
                if (s > 0L && e > s) totalMs += (e - s)
            }
            if (totalMs >= budgetMin * 60_000L) {
                return JSONObject()
                    .put("should_stop", true)
                    .put("stop_reason", "已达到本次时长预算。")
                    .put("course_id", courseId)
                    .put("mode", mode)
            }
        }

        val chapterTargets = fw.optJSONObject("chapter_targets") ?: JSONObject()
        val scopeTargetAbilities = mutableSetOf<String>()
        if (scope == "chapter" || scope == "chapters") {
            for (cid in scopeIds) {
                chapterTargets.optJSONObject(cid)?.optJSONArray("ability_ids")?.strings()?.let {
                    scopeTargetAbilities.addAll(it)
                }
            }
        }

        data class Candidate(val dimId: String, val abilityId: String, val name: String, val chapters: List<String>)
        val allCandidates = mutableListOf<Candidate>()
        fw.optJSONArray("dimensions")?.objects().orEmpty().forEach { dim ->
            val did = dim.optString("id")
            dim.optJSONArray("sub_abilities")?.objects().orEmpty().forEach { ab ->
                allCandidates.add(
                    Candidate(
                        dimId = did,
                        abilityId = ab.optString("id"),
                        name = ab.optString("name"),
                        chapters = ab.optJSONArray("chapter_ids")?.strings().orEmpty(),
                    ),
                )
            }
        }

        val filtered = when (scope) {
            "chapter", "chapters" -> if (scopeIds.isEmpty()) allCandidates else allCandidates.filter { c ->
                c.chapters.any { it in scopeIds } || c.abilityId in scopeTargetAbilities
            }.ifEmpty { allCandidates }
            "ability" -> if (scopeIds.isEmpty()) allCandidates else allCandidates.filter { it.abilityId in scopeIds }
                .ifEmpty { allCandidates }
            else -> allCandidates
        }

        if (filtered.isEmpty()) {
            return JSONObject()
                .put("should_stop", true)
                .put("stop_reason", "当前范围下没有可用子能力。")
                .put("course_id", courseId)
                .put("mode", mode)
        }

        // 基于证据统计每个子能力的频次、到期复习与近期失误
        data class AbStat(
            var obsCount: Int = 0,
            var independentPasses: Int = 0,
            var dueNow: Boolean = false,
            var trailingFails: Int = 0,
        )
        val evByAbility = mutableMapOf<String, MutableList<JSONObject>>()
        val evKeys = evidence.keys()
        while (evKeys.hasNext()) {
            val ev = evidence.optJSONObject(evKeys.next()) ?: continue
            if (ev.optBoolean("voided", false)) continue
            if (ev.optString("course_id") != courseId) continue
            val aid = ev.optString("ability_id").trim()
            if (aid.isEmpty()) continue
            evByAbility.getOrPut(aid) { mutableListOf() }.add(ev)
        }

        val stats = filtered.associate { c ->
            val rows = evByAbility[c.abilityId].orEmpty().sortedBy { it.optLong("submitted_at", 0L) }
            val uniqueQ = rows.map { it.optString("question_id").ifBlank { it.optString("id") } }.distinct().size
            val indPasses = rows.filter { !isAssistedEvidence(it) && it.optBoolean("passed", false) }
                .map { it.optString("question_id").ifBlank { it.optString("id") } }.distinct().size
            val due = rows.any {
                val d = it.optString("due_day").trim()
                d.isNotEmpty() && d <= todayDay
            }
            var tFails = 0
            for (k in rows.indices.reversed()) {
                if (!rows[k].optBoolean("passed", false)) tFails += 1 else break
            }
            c.abilityId to AbStat(uniqueQ, indPasses, due, tFails)
        }

        val chosen = when {
            scope == "diagnosis" -> filtered.minWith(
                compareBy<Candidate>(
                    { if (stats.getValue(it.abilityId).obsCount == 0) 0 else 1 },
                    { stats.getValue(it.abilityId).obsCount },
                    { it.abilityId },
                ),
            )
            mode == "independent" -> filtered.minWith(
                compareBy<Candidate>(
                    { if (stats.getValue(it.abilityId).dueNow) 0 else 1 },
                    { if (stats.getValue(it.abilityId).obsCount == 0) 1 else if (stats.getValue(it.abilityId).independentPasses < 2) 0 else 2 },
                    { stats.getValue(it.abilityId).obsCount },
                    { it.abilityId },
                ),
            )
            mode == "practice" -> filtered.minWith(
                compareBy<Candidate>(
                    { if (stats.getValue(it.abilityId).trailingFails > 0) 0 else 1 },
                    { if (stats.getValue(it.abilityId).obsCount == 0) 0 else 1 },
                    { stats.getValue(it.abilityId).independentPasses },
                    { it.abilityId },
                ),
            )
            else -> filtered.minWith(
                compareBy<Candidate>(
                    { if (stats.getValue(it.abilityId).dueNow) 0 else 1 },
                    { if (stats.getValue(it.abilityId).trailingFails > 0) 0 else 1 },
                    { if (stats.getValue(it.abilityId).obsCount == 0) 0 else 1 },
                    { stats.getValue(it.abilityId).independentPasses },
                    { it.abilityId },
                ),
            )
        }

        val cs = stats.getValue(chosen.abilityId)
        val effMode = when {
            mode == "practice" -> "practice"
            cs.dueNow -> "review"
            mode == "independent" -> "test"
            else -> if (cs.obsCount == 0 || cs.trailingFails >= 2) "practice" else "test"
        }
        val chapterId = chosen.chapters.firstOrNull { it in scopeIds } ?: chosen.chapters.firstOrNull().orEmpty()
        val targetLevel = chapterTargets.optJSONObject(chapterId)?.optString("target_level")
            ?.takeIf { it in CompetencyFramework.LEVELS } ?: "III"
        val reason = when {
            scope == "diagnosis" && cs.obsCount == 0 -> "摸底优先覆盖尚未测试的子能力。"
            cs.dueNow -> "已到隔日复验日期，安排复习巩固。"
            cs.trailingFails > 0 -> "近期存在失误记录，安排针对性强化。"
            cs.obsCount == 0 -> "尚未建立能力证据，先采集首条样本。"
            else -> "继续补充不同情境下的证据以巩固等级。"
        }

        return JSONObject()
            .put("should_stop", false)
            .put("stop_reason", "")
            .put("course_id", courseId)
            .put("ability_id", chosen.abilityId)
            .put("ability_name", chosen.name)
            .put("dimension_id", chosen.dimId)
            .put("chapter_id", chapterId)
            .put("mode", mode)
            .put("effective_mode", effMode)
            .put("question_type", if (qType == "auto") "normal" else qType)
            .put("difficulty", diffMid)
            .put("novelty", novMid)
            .put("target_level", targetLevel)
            .put("reason", reason)
    }

    /** 基于已保存素养体系与跨章全部证据生成教学指导（纯本地计算，0 模型调用）。 */
    fun buildTeachingGuidance(
        comp: JSONObject,
        courseId: String,
        chapterId: String = "",
        asOfDay: String = "",
    ): String {
        CompetencyEvidence.ensureComp(comp)
        val fw = comp.optJSONObject("frameworks")?.optJSONObject(courseId) ?: return ""
        val profile = CompetencyEvidence.computeProfile(
            comp = comp,
            courseId = courseId,
            startDay = "",
            endDay = asOfDay,
            chapterId = "",
        )
        if (profile.optBoolean("framework_missing", false) || profile.optInt("tested_abilities", 0) <= 0) {
            return ""
        }

        val chapterTargetIds = if (chapterId.isNotBlank()) {
            fw.optJSONObject("chapter_targets")?.optJSONObject(chapterId)
                ?.optJSONArray("ability_ids")?.strings().orEmpty().toSet()
        } else emptySet()

        // 收集各子能力最近失误错因（跨章聚合）
        val evMap = comp.optJSONObject("evidence") ?: JSONObject()
        val failCausesByAbility = mutableMapOf<String, MutableList<Pair<Long, String>>>()
        val evKeys = evMap.keys()
        while (evKeys.hasNext()) {
            val ev = evMap.optJSONObject(evKeys.next()) ?: continue
            if (ev.optBoolean("voided", false)) continue
            if (ev.optString("course_id") != courseId) continue
            if (asOfDay.isNotBlank()) {
                val day = ev.optString("submitted_day").trim()
                if (day.isNotEmpty() && day > asOfDay) continue
            }
            if (!ev.optBoolean("passed", false)) {
                val aid = ev.optString("ability_id").trim()
                val cause = ev.optString("cause").trim()
                if (aid.isNotEmpty() && cause.isNotEmpty()) {
                    failCausesByAbility.getOrPut(aid) { mutableListOf() }.add(ev.optLong("submitted_at", 0L) to cause)
                }
            }
        }

        data class WeakItem(
            val isCurrentChapter: Boolean,
            val trailingFails: Int,
            val status: String,
            val name: String,
            val line: String,
        )

        val strongItems = mutableListOf<String>()
        val weakItems = mutableListOf<WeakItem>()
        val dims = profile.optJSONArray("dimensions") ?: JSONArray()
        for (i in 0 until dims.length()) {
            val dim = dims.optJSONObject(i) ?: continue
            val subs = dim.optJSONArray("sub_abilities") ?: continue
            for (j in 0 until subs.length()) {
                val sub = subs.optJSONObject(j) ?: continue
                val aid = sub.optString("id")
                val name = sub.optString("name").ifBlank { aid }
                val obsCount = sub.optInt("observation_count", 0)
                if (obsCount <= 0) continue

                val confLevel = sub.optString("confirmed_level")
                val confRank = CompetencyFramework.levelRank(confLevel)
                val status = sub.optString("status")
                val trailing = sub.optInt("trailing_failures", 0)
                val (_, fwAb) = CompetencyFramework.findAbility(fw, aid)
                val chapters = fwAb?.optJSONArray("chapter_ids")?.strings().orEmpty()
                val inCurrentChapter = chapterId.isNotBlank() && (chapterId in chapters || aid in chapterTargetIds)

                val isWeak = status in listOf("有失误记录", "待复验") || trailing > 0 || (confRank in 1..2)
                if (confRank >= 3 && status == "已确认") {
                    strongItems.add("$name（已确认 $confLevel 级）")
                }
                if (isWeak) {
                    val recentCauses = failCausesByAbility[aid].orEmpty()
                        .sortedByDescending { it.first }
                        .map { it.second }
                        .distinct()
                        .take(3)
                    val typicalMistakes = fwAb?.optJSONArray("typical_mistakes")?.strings().orEmpty()
                        .map { it.trim() }
                        .filter { it.isNotEmpty() }
                        .take(2)
                    val scopeTag = if (inCurrentChapter) "本章节关联" else "跨章节高频"
                    val detailParts = buildList {
                        add(scopeTag)
                        add(status)
                        if (trailing > 0) add("连错${trailing}次")
                        if (recentCauses.isNotEmpty()) add("近期错因：${recentCauses.joinToString("、")}")
                        if (typicalMistakes.isNotEmpty()) add("典型易错：${typicalMistakes.joinToString("、")}")
                    }
                    weakItems.add(
                        WeakItem(
                            isCurrentChapter = inCurrentChapter,
                            trailingFails = trailing,
                            status = status,
                            name = name,
                            line = "- $name（${detailParts.joinToString("；")}）",
                        ),
                    )
                }
            }
        }

        if (strongItems.isEmpty() && weakItems.isEmpty()) return ""

        val sortedWeak = weakItems.sortedWith(
            compareByDescending<WeakItem> { it.isCurrentChapter }
                .thenByDescending { it.trailingFails }
                .thenBy { if (it.status == "有失误记录") 0 else 1 }
                .thenBy { it.name },
        ).take(5)

        return buildString {
            if (strongItems.isNotEmpty()) {
                appendLine("已稳固优势能力（可适当提高迁移难度，不必重复铺垫基础）：${strongItems.take(4).joinToString("、")}")
            }
            if (sortedWeak.isNotEmpty()) {
                appendLine("需重点关照的薄弱/待复验能力：")
                sortedWeak.forEach { appendLine(it.line) }
            }
        }.trim()
    }
}
