package com.obliphur.oit.core

import org.json.JSONObject
import java.time.LocalDate

/** 归档保存已结算场次；读画像时在副本上叠加最近十场和仍待复核的场次。 */
internal object CourseProfile {
    enum class Action(val label: String) {
        RESUME("继续作答"), REVIEW("延迟复验"), PREP("前置补习"), VARIANT("错因变式"),
        TEST("独立检验"), RETEST("独立复测"), STUDY("按进度学习")
    }

    data class Point(
        val lesson: GaokaoLesson, val total: Int, val independent: Int, val passed: Int,
        val assisted: Int, val reviews: Int, val lastDay: String, val lastIndependent: String,
        val recurring: String, val trend: String, val action: Action, val reason: String,
        val teaching: String, val exercise: String, val evidence: JSONObject,
    )

    data class Chapter(val points: List<Point>, val next: Point?) {
        val due = points.count { it.action == Action.REVIEW }
        val measured = points.count { it.total > 0 }
        val stable = points.count { it.lesson.mastery.optInt("level") == 6 }
        val independent = points.sumOf { it.independent }
        val passed = points.sumOf { it.passed }
    }

    private fun date(value: String): LocalDate? = runCatching { LocalDate.parse(value) }.getOrNull()
    private fun JSONObject.count(key: String) = optInt(key).coerceAtLeast(0)
    private fun JSONObject.increment(key: String) = put(key, count(key) + 1)
    private fun valid(row: JSONObject) = row.optString("mode") in CourseMastery.modes && row.opt("passed") is Boolean

    fun sessions(history: org.json.JSONArray?): List<List<JSONObject>> {
        val groups = linkedMapOf<Any, MutableMap<Int, JSONObject>>()
        for (i in 0 until (history?.length() ?: 0)) {
            val row = history?.optJSONObject(i)?.takeIf(::valid) ?: continue
            val key: Any = row.optString("session").takeIf { it.isNotBlank() } ?: i
            groups.getOrPut(key) { linkedMapOf() }[row.optInt("part", 1)] = row
        }
        return groups.values.map { it.values.toList() }
    }

    // 画像只读取归档计数，避免复制题干、答案及旧版统计基线。
    fun totals(source: JSONObject?): JSONObject {
        if (source == null) return JSONObject()
        val keys = source.keys().asSequence().filterNot { it in setOf("records", "legacy", "compact") }.toList()
        val stats = JSONObject()
        for (key in keys) stats.put(key, source.get(key))
        return JSONObject(stats.toString())
    }

    fun accumulate(archive: JSONObject, row: JSONObject) {
        if (!valid(row)) return
        val mode = row.optString("mode")
        val passed = row.optBoolean("passed")
        val independent = mode != "practice"
        val day = date(row.optString("day"))?.toString()
        for (key in listOf("independent", "passed", "assisted", "reviews")) {
            if (!archive.has(key)) archive.put(key, 0)
        }
        if (!archive.has("last_independent")) archive.put("last_independent", "")
        if (!archive.has("last_day")) archive.put("last_day", "")
        val causes = archive.optJSONObject("causes") ?: JSONObject().also { archive.put("causes", it) }
        if (row.optInt("part") == 1 && row.has("session")) {
            archive.increment("sessions")
            for (key in listOf("answer_ms", "wait_ms")) archive.put(key, archive.optLong(key) + row.optLong(key))
        }
        if (row.optString("review_state") in setOf("争议中", "已作废")) return
        archive.increment("total")
        if (day != null && day > archive.optString("last_day")) archive.put("last_day", day)
        if (row.has("excluded")) {
            if (row.optString("excluded") == "关键提示") archive.increment("assisted")
            return
        }
        if (independent) {
            val key = row.optString("point")
            if (key.isNotBlank()) {
                val points = archive.optJSONObject("points") ?: JSONObject().also { archive.put("points", it) }
                val counts = points.optJSONArray(key) ?: org.json.JSONArray().put(0).put(0)
                counts.put(0, counts.optInt(0) + 1)
                if (passed) counts.put(1, counts.optInt(1) + 1)
                points.put(key, counts)
            }
            archive.increment("independent")
            if (passed) {
                archive.increment("passed")
                if (day != null && day > archive.optString("last_independent") && row.optBoolean("complete", true)) archive.put("last_independent", day)
                if (mode == "review") archive.increment("reviews")
            }
        } else if (row.optInt("hint") > 0) archive.increment("assisted")
        val cause = row.optString("cause")
        if (!passed && cause in CourseMastery.causes) causes.increment(cause)
    }

    fun point(lesson: GaokaoLesson, today: LocalDate = LocalDate.now()): Point {
        val m = lesson.mastery
        val archive = totals(m.optJSONObject("archive"))
        val history = m.optJSONArray("history")
        val groups = sessions(history)
        groups.flatten().forEach { accumulate(archive, it) }
        val recent = groups.mapNotNull { group ->
            val eligible = group.filterNot { it.has("excluded") || it.optString("review_state") in setOf("争议中", "已作废") }
            eligible.lastOrNull { !it.optBoolean("passed") } ?: eligible.lastOrNull()
        }
        val weak = groups.lastOrNull().orEmpty().filter { !it.optBoolean("passed") && it.has("part") && !it.has("excluded") && it.optString("review_state") != "争议中" }
            .map { it.optString("point").ifBlank { "第" + it.optInt("part") + "项" } }.distinct()
        val pending = groups.lastOrNull().orEmpty().filter { it.has("excluded") || it.optString("review_state") == "争议中" }
            .map { it.optString("point").ifBlank { "第" + it.optInt("part") + "项" } }.distinct()
        val target = (if (weak.isEmpty()) "" else "待补强：" + weak.joinToString("、") + "。") +
            (if (pending.isEmpty()) "" else "待短题确认：" + pending.joinToString("、") + "。")
        val total = archive.count("total")
        val independent = archive.count("independent").coerceAtMost(total)
        val passed = archive.count("passed").coerceAtMost(independent)
        val assisted = archive.count("assisted").coerceAtMost(total - independent)
        val last = archive.optString("last_independent")
        val causes = archive.optJSONObject("causes") ?: JSONObject()
        val recurring = CourseMastery.causes.filter { it != "待确认" && causes.count(it) >= 2 }
            .sortedByDescending { causes.count(it) }.take(2).joinToString("、") { it + "×" + causes.count(it) }
        val trend = recent.filter { it.optString("mode") != "practice" }.takeLast(5)
            .joinToString(" → ") { if (it.optBoolean("passed")) "对" else "错" }
        val errors = recent.takeLastWhile { !it.optBoolean("passed") }.size
        val prepRecord = lesson.studio.optJSONObject("prep")
        val prepOutcome = prepRecord?.optString("outcome").orEmpty()
        val prepPassed = prepRecord?.optBoolean("passed") == true && prepOutcome != "ruled_out"
        val prepResolved = prepOutcome in setOf("confirmed", "ruled_out") || prepPassed
        val stale = date(last)?.isBefore(today.minusDays(14)) == true
        val (action, baseReason) = when {
            m.has("active") -> Action.RESUME to "有未提交的检验"
            pending.isNotEmpty() && weak.isEmpty() -> Action.TEST to "独立验证"
            CourseMastery.due(m, today) -> Action.REVIEW to "复验已到期 · " + m.optString("due")
            errors >= 2 && !prepResolved -> Action.PREP to "连续" + errors + "次未通过，先查缺再练习"
            errors > 0 && CourseMastery.allowed(m, "variant") -> Action.VARIANT to
                if (errors >= 2 && prepPassed) "已通过前置补习，换情境检验" else "上次未通过，换一道题再试"
            errors > 0 -> Action.TEST to "上次未通过，换题检验"
            m.optInt("level") == 3 || (total > 0 && independent == 0) -> Action.TEST to "辅助练习后需独立验证"
            lesson.status == "done" && total == 0 -> Action.TEST to "课时已完成，尚无检验记录"
            stale -> Action.RETEST to "距离上次独立通过已超过14天"
            else -> Action.STUDY to "按原课表继续"
        }
        val evidenceParts = mutableListOf<String>()
        recent.lastOrNull()?.let { row ->
            row.optString("day").takeIf { it.isNotBlank() }?.let(evidenceParts::add)
            row.optString("point").takeIf { it.isNotBlank() }?.let { evidenceParts.add("目标：$it") }
            row.optString("cause").takeIf { it.isNotBlank() }?.let { evidenceParts.add("错因：$it") }
            if (row.optInt("hint") > 0) evidenceParts.add("使用提示 L${row.optInt("hint")}")
            evidenceParts.add(if (row.optBoolean("passed")) "最近通过" else "最近未通过")
        }
        if (errors >= 2) evidenceParts.add("连续未通过场次：$errors")
        when (prepOutcome) {
            "confirmed" -> evidenceParts.add("短题确认：${prepRecord?.optString("focus")}")
            "ruled_out" -> evidenceParts.add("短题排除候选：${prepRecord?.optString("focus")}，转查其他原因")
            "inconclusive" -> evidenceParts.add("短题证据不足，暂不调整掌握判断")
        }
        val reason = baseReason + evidenceParts.takeIf { it.isNotEmpty() }?.joinToString("；", prefix = " · ").orEmpty()
        val cause = recent.lastOrNull()?.optString("cause")?.takeIf { it in CourseMastery.causes && it != "待确认" }
        val lastHint = recent.lastOrNull()?.optInt("hint") ?: 0
        val (teaching, exercise) = when {
            total == 0 -> "" to ""
            action == Action.PREP -> "先用一个小问题检查前置概念，再分步讲透首处易错点。" to "先考一个必要基础，减少无关条件。"
            errors > 0 -> "围绕上次错因，用正反例对照，引导学生解释依据。" to "保留关键考点，降低计算负担，换一个情境。"
            lastHint > 0 || m.optInt("level") == 3 -> "先请学生回忆第一步，逐步撤去上次的帮助。" to "用常规难度检验同一方法，避免额外干扰。"
            stale || action == Action.REVIEW -> "先让学生闭卷复述，再补讲遗漏。" to "保持原考点，换材料检查延迟迁移。"
            recent.filter { it.optString("mode") != "practice" }.takeLast(2).count { it.optBoolean("passed") } == 2 && m.optInt("level") >= 4 -> "略过重复演算，追问方法的适用边界。" to "适度增加迁移要求，改换设问而非增加算量。"
            else -> "让学生先解释解法依据，再补充边界条件。" to "采用同难度的新设问。"
        }
        val focus = cause?.let { "复核" + it + "。" } ?: ""
        return Point(lesson, total, independent, passed, assisted, archive.count("reviews"), archive.optString("last_day"),
            last, recurring, trend, action, target + reason, teaching + focus + target, exercise + focus + target, archive)
    }

    fun chapter(track: GaokaoTrack, today: LocalDate = LocalDate.now()): Chapter {
        val points = track.lessons.map { point(it, today) }
        val target = points.filter { it.action != Action.STUDY }.minWithOrNull(
            compareBy<Point> { it.action.ordinal }.thenBy { it.lesson.mastery.optString("due") }.thenBy { it.lesson.index }
        ) ?: points.firstOrNull { it.lesson.id == track.nextLessonId && !track.allDone }
        return Chapter(points, target)
    }
}
