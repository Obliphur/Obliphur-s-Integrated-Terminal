package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.roundToLong

/**
 * 教学实证与进阶分析（纯本地计算，0 模型调用，不涉及复习/遗忘曲线调度），
 * 与桌面 course/learning_analytics.py 口径一致。
 */
internal object LearningAnalytics {
    const val VELOCITY_BENCHMARK_NOTE = "当前仅汇总 OIT 内部实测样本；与学校教育效率比较仍需独立外部对照基准。"

    val strategyLabels: Map<String, String> = mapOf(
        "counterexample_first" to "反例与对照辨析",
        "visual_model_first" to "直观与情境建模",
        "free_output_first" to "先尝试后诊断纠错",
        "worked_example" to "例题拆解与迁移",
        "scaffolded" to "分步引导与追问",
        "first_principles" to "第一性原理推导",
    )

    // 旧策略 ID 合并映射：仅在读取、归因与统计时归一化，不改写磁盘历史记录。
    val strategyAliases: Map<String, String> = mapOf(
        "contrast_analysis" to "counterexample_first",
        "context_modeling" to "visual_model_first",
        "attempt_first" to "free_output_first",
        "teach_back" to "free_output_first",
        "error_diagnosis" to "free_output_first",
        "socratic_questioning" to "scaffolded",
    )

    fun normalizeStrategyId(raw: String?): String {
        val sid = raw?.trim().orEmpty()
        return strategyAliases[sid] ?: sid
    }

    private val defaultTargetSec: Map<String, Int> = mapOf(
        "choice" to 120,
        "fill_blank" to 180,
        "open_ended" to 480,
        "composite" to 720,
        "extended" to 900,
    )

    private fun round1(v: Double): Double = (v * 10.0).roundToLong() / 10.0
    private fun round2(v: Double): Double = (v * 100.0).roundToLong() / 100.0
    private fun round4(v: Double): Double = (v * 10000.0).roundToLong() / 10000.0

    private fun isAssisted(ev: JSONObject): Boolean =
        ev.optBoolean("assisted", false) || ev.optBoolean("converted_to_practice", false) ||
            ev.optString("effective_mode") == "practice"

    private fun durationMs(ev: JSONObject): Long =
        ev.optLong("answer_ms", 0L).takeIf { it > 0L } ?: ev.optLong("elapsed_ms", 0L).coerceAtLeast(0L)

    private fun filterValid(rows: List<JSONObject>, courseId: String): List<JSONObject> {
        val cid = courseId.trim().ifEmpty { "all" }
        return rows.filter { !it.optBoolean("voided", false) && (cid == "all" || it.optString("course_id") == cid) }
            .sortedWith(compareBy<JSONObject>({ it.optLong("submitted_at", 0L) }, { it.optString("submitted_day") }, { it.optString("id") }))
    }

    fun computeLearningVelocity(evRows: List<JSONObject>, courseId: String = "all"): JSONObject {
        val rows = filterValid(evRows, courseId)
        val byAb = rows.filter { it.optString("ability_id").isNotBlank() }.groupBy { it.optString("ability_id") }
        val items = JSONArray()
        val mDur = mutableListOf<Long>()
        val mAtt = mutableListOf<Int>()
        val mHints = mutableListOf<Int>()
        var transferTotal = 0
        var transferPass = 0
        var masteredCnt = 0

        for ((aid, arows) in byAb.toSortedMap()) {
            val firstSeen = arows.first().optLong("submitted_at", 0L)
            var att = 0
            var hints = 0
            var durSum = 0L
            var hasDur = false
            var mastered = false
            var masteredAt = 0L
            val seenCtx = mutableSetOf<String>()
            var tSeen = 0
            var tPass = 0

            for (r in arows) {
                val ctx = r.optString("context_tag").trim()
                val indep = !isAssisted(r)
                val passed = r.optBoolean("passed", false)
                val h = r.optInt("hint_count", 0).coerceAtLeast(0)
                val d = durationMs(r)
                if (!mastered) {
                    att++
                    hints += h
                    if (d > 0L) { durSum += d; hasDur = true }
                    if (indep && passed && h == 0) {
                        mastered = true
                        masteredAt = r.optLong("submitted_at", 0L)
                    }
                } else if (ctx.isNotEmpty() && ctx !in seenCtx && indep) {
                    tSeen++
                    if (passed) tPass++
                }
                if (ctx.isNotEmpty()) seenCtx.add(ctx)
            }
            transferTotal += tSeen
            transferPass += tPass
            if (mastered) {
                masteredCnt++
                mAtt.add(att)
                mHints.add(hints)
                if (hasDur) mDur.add(durSum)
            }
            items.put(
                JSONObject()
                    .put("ability_id", aid)
                    .put("mastered", mastered)
                    .put("attempts", arows.size)
                    .put("attempts_to_master", if (mastered) att else JSONObject.NULL)
                    .put("hints_to_master", if (mastered) hints else JSONObject.NULL)
                    .put("active_ms_to_master", if (mastered && hasDur) durSum else JSONObject.NULL)
                    .put("elapsed_days_to_master", if (mastered && firstSeen > 0L && masteredAt >= firstSeen) round2((masteredAt - firstSeen) / 86_400_000.0) else JSONObject.NULL)
                    .put("transfer_rate", if (tSeen > 0) round4(tPass.toDouble() / tSeen) else JSONObject.NULL)
                    .put("transfer_samples", tSeen),
            )
        }
        return JSONObject()
            .put("abilities_tracked", byAb.size)
            .put("abilities_mastered", masteredCnt)
            .put("avg_attempts_to_master", if (mAtt.isNotEmpty()) round2(mAtt.average()) else JSONObject.NULL)
            .put("avg_hints_to_master", if (mHints.isNotEmpty()) round2(mHints.average()) else JSONObject.NULL)
            .put("avg_active_ms_to_master", if (mDur.isNotEmpty()) mDur.average().roundToLong() else JSONObject.NULL)
            .put("transfer_rate", if (transferTotal > 0) round4(transferPass.toDouble() / transferTotal) else JSONObject.NULL)
            .put("transfer_samples", transferTotal)
            .put("benchmark_note", VELOCITY_BENCHMARK_NOTE)
            .put("items", items)
    }

    fun computeStrategyEffectiveness(evRows: List<JSONObject>, courseId: String = "all", minSamples: Int = 5): JSONObject {
        val rows = filterValid(evRows, courseId)
        val groups = rows.filter { normalizeStrategyId(it.optString("teaching_strategy")).isNotBlank() }
            .groupBy { it.optString("course_id").ifBlank { "unknown" } to normalizeStrategyId(it.optString("teaching_strategy")) }
        val stats = JSONArray()
        val qualified = mutableListOf<Triple<String, Double, Int>>()
        for ((key, srows) in groups.entries.sortedBy { "${it.key.first}:${it.key.second}" }) {
            val indep = srows.filter { !isAssisted(it) }
            val nIndep = indep.size
            val rate = if (nIndep > 0) round4(indep.map {
                it.optDouble("strategy_score", if (it.optBoolean("passed")) 1.0 else 0.0)
            }.average()) else null
            val avgH = round2(srows.map { it.optInt("hint_count", 0).coerceAtLeast(0) }.average())
            val suf = nIndep >= maxOf(1, minSamples)
            if (suf && rate != null) qualified.add(Triple(key.second, rate, nIndep))
            stats.put(
                JSONObject()
                    .put("course_id", key.first)
                    .put("strategy", key.second)
                    .put("label", strategyLabels[key.second] ?: key.second)
                    .put("samples", srows.size)
                    .put("independent_samples", nIndep)
                    .put("independent_pass_rate", rate ?: JSONObject.NULL)
                    .put("avg_hints", avgH)
                    .put("sufficient", suf)
                    .put("confidence", if (suf) "sufficient" else "insufficient"),
            )
        }
        val rec: Any = if (qualified.isEmpty() || groups.filterValues { rs -> rs.any { !isAssisted(it) } }.keys.map { it.first }.distinct().size != 1) JSONObject.NULL else {
            val sorted = qualified.sortedWith(compareByDescending<Triple<String, Double, Int>> { it.second }.thenByDescending { it.third }.thenBy { it.first })
            val best = sorted[0]
            val marginPp = if (sorted.size >= 2) round1((best.second - sorted[1].second) * 100.0) else null
            JSONObject()
                .put("strategy", best.first)
                .put("label", strategyLabels[best.first] ?: best.first)
                .put("independent_pass_rate", best.second)
                .put("independent_samples", best.third)
                .put("margin_pp", marginPp ?: JSONObject.NULL)
                .put("actionable", marginPp != null && marginPp >= 10.0)
        }
        return JSONObject().put("min_samples", minSamples).put("strategies", stats).put("recommended", rec)
    }

    fun calibrateDifficulty(evRows: List<JSONObject>, courseId: String = "all", minSamples: Int = 3): JSONObject {
        val rows = filterValid(evRows, courseId)
        val byQ = rows.groupBy { it.optString("question_id").ifBlank { it.optString("id") } }
        val items = JSONArray()
        val errs = mutableListOf<Double>()
        for ((qid, qrows) in byQ.toSortedMap()) {
            val preset = qrows.map { it.optDouble("difficulty", 50.0) }.average()
            if (qrows.size < maxOf(1, minSamples)) {
                items.put(JSONObject().put("question_id", qid).put("samples", qrows.size)
                    .put("preset_difficulty", round1(preset)).put("empirical_difficulty", JSONObject.NULL)
                    .put("delta", JSONObject.NULL).put("status", "样本不足"))
                continue
            }
            val passRate = qrows.count { it.optBoolean("passed", false) }.toDouble() / qrows.size
            val hintRate = qrows.count { it.optInt("hint_count", 0) > 0 }.toDouble() / qrows.size
            val emp = round1(((1.0 - passRate) * 80.0 + hintRate * 15.0 + 5.0).coerceIn(5.0, 95.0))
            val delta = round1(emp - preset)
            errs.add(abs(delta))
            val status = when { delta >= 12.0 -> "偏难"; delta <= -12.0 -> "偏易"; else -> "匹配" }
            items.put(JSONObject().put("question_id", qid).put("samples", qrows.size)
                .put("preset_difficulty", round1(preset)).put("empirical_difficulty", emp)
                .put("delta", delta).put("status", status))
        }
        return JSONObject()
            .put("min_samples", minSamples)
            .put("calibrated_count", errs.size)
            .put("mean_abs_error", if (errs.isNotEmpty()) round1(errs.average()) else JSONObject.NULL)
            .put("items", items)
    }

    fun buildIsomorphicVariantPrompt(exercise: JSONObject, targetCause: String = "", difficultyOffset: Int = 0): String {
        val stem = exercise.optString("stem").trim().take(1200)
        val qtype = exercise.optString("question_type", "open_ended").ifBlank { "open_ended" }
        val baseDiff = exercise.optInt("difficulty", 50)
        val targetDiff = (baseDiff + difficultyOffset).coerceIn(10, 95)
        val cause = if (targetCause.isNotBlank()) LearningReport.normalizeErrorCause(targetCause) else ""
        return buildString {
            appendLine("请基于以下原题的底层逻辑与解题结构，生成 1 道全新情境与数值的同构变式题（禁止仅替换表面数字）。")
            appendLine("原题型：$qtype | 目标难度：$targetDiff（原难度 $baseDiff）")
            if (cause.isNotEmpty() && cause != "未标注错因") {
                appendLine("针对错因：$cause（定向强化：${LearningReport.errorCauseAction(cause)}）")
            }
            appendLine("原题干参考：\n$stem")
            append("要求：保留核心方法迁移点，改动条件表述或场景载体，同步给出完整标准答案与分步解析。")
        }
    }

    fun analyzeExamPacing(items: List<JSONObject>, totalMinutes: Double, subject: String = ""): JSONObject {
        val totalBudgetSec = maxOf(60.0, totalMinutes * 60.0)
        if (items.isEmpty()) {
            return JSONObject().put("subject", subject).put("total_budget_sec", totalBudgetSec.roundToInt())
                .put("total_actual_sec", 0).put("utilization_pct", 0.0)
                .put("over_budget_items", JSONArray()).put("rushed_items", JSONArray())
                .put("advice", "暂无作答耗时记录。")
        }
        val weights = items.map {
            val b = it.optDouble("budget_sec", 0.0)
            if (b > 0.0) b else (defaultTargetSec[it.optString("question_type", "open_ended").lowercase()] ?: 480).toDouble()
        }
        val scale = totalBudgetSec / (weights.sum().takeIf { it > 0.0 } ?: 1.0)
        val over = JSONArray()
        val rushed = JSONArray()
        var actualTotal = 0.0
        var overN = 0
        var overPass = 0
        var withinN = 0
        var withinPass = 0
        items.forEachIndexed { idx, it ->
            val budget = weights[idx] * scale
            val actual = it.optDouble("actual_sec", 0.0).takeIf { v -> v > 0.0 } ?: (it.optLong("actual_ms", 0L) / 1000.0)
            actualTotal += actual.coerceAtLeast(0.0)
            val hasPass = it.has("passed") && !it.isNull("passed")
            val passed = hasPass && it.optBoolean("passed", false)
            val qid = it.optString("id").ifBlank { it.optString("question_id").ifBlank { "q${idx + 1}" } }
            if (actual > budget * 1.25) {
                over.put(JSONObject().put("id", qid).put("budget_sec", budget.roundToInt()).put("actual_sec", actual.roundToInt()))
                if (hasPass) { overN++; if (passed) overPass++ }
            } else {
                if (hasPass) { withinN++; if (passed) withinPass++ }
                if (actual > 0.0 && actual < budget * 0.4 && hasPass && !passed) {
                    rushed.put(JSONObject().put("id", qid).put("budget_sec", budget.roundToInt()).put("actual_sec", actual.roundToInt()))
                }
            }
        }
        val util = round1(actualTotal * 100.0 / totalBudgetSec)
        val advice = when {
            over.length() > 0 && rushed.length() > 0 -> "部分题目超时挤占后续时间，导致后段出现仓促失误；建议设定单题止损线。"
            over.length() > 0 -> "存在明显超预算题目，建议在卡壳超过 1.25 倍预算时先跳过保分。"
            rushed.length() > 0 -> "存在耗时过短但答错的仓促失误题，建议在提交前留出核验条件的时间。"
            util > 100.0 -> "总耗时超出考试预算，需压缩基础题耗时并提升熟练度。"
            else -> "整体时间分配较为均衡。"
        }
        return JSONObject()
            .put("subject", subject)
            .put("total_budget_sec", totalBudgetSec.roundToInt())
            .put("total_actual_sec", actualTotal.roundToInt())
            .put("utilization_pct", util)
            .put("over_budget_items", over)
            .put("rushed_items", rushed)
            .put("over_budget_pass_rate", if (overN > 0) round4(overPass.toDouble() / overN) else JSONObject.NULL)
            .put("within_budget_pass_rate", if (withinN > 0) round4(withinPass.toDouble() / withinN) else JSONObject.NULL)
            .put("advice", advice)
    }

    fun buildSummary(
        evRows: List<JSONObject>,
        courseId: String = "all",
        sessions: JSONObject = JSONObject(),
        adaptiveEnabled: Boolean = true,
    ): JSONObject {
        val vel = computeLearningVelocity(evRows, courseId).apply { remove("items") }
        val strat = computeStrategyEffectiveness(TeachingOutcome.strategySamples(evRows, sessions), courseId)
        val effect = TeachingPolicy.buildTeachingEffectReport(evRows, sessions, courseId, adaptiveEnabled)
        val calib = calibrateDifficulty(evRows, courseId).let {
            JSONObject().put("min_samples", it.getInt("min_samples"))
                .put("calibrated_count", it.getInt("calibrated_count"))
                .put("mean_abs_error", it.opt("mean_abs_error"))
        }
        return JSONObject().put("velocity", vel).put("strategy", strat)
            .put("teaching_effect", effect).put("difficulty_calibration", calib)
    }
}
