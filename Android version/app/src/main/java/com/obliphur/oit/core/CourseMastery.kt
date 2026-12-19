package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate

/** 和课时完成度独立的验证记录。仅客户端根据实际模式和提示次数调整等级。 */
internal object CourseMastery {
    val modes = mapOf("practice" to "辅助练习", "test" to "独立检验", "variant" to "错因变式", "review" to "延迟复验")
    val causes = listOf("知识缺失", "概念误解", "条件遗漏", "建模困难", "思路缺失", "推理断裂", "运算失误", "表达不规范", "待确认")
    val hints = listOf("提醒条件", "指出知识点", "引导选方法", "给关键步骤", "完整解析")
    private val levels = mapOf(3 to "辅助运用", 4 to "独立运用", 5 to "灵活运用", 6 to "稳定掌握")

    fun label(m: JSONObject): String = levels[m.optInt("level")] ?: "未验证"

    fun due(m: JSONObject, day: LocalDate = LocalDate.now()): Boolean =
        m.optInt("level") in 4..5 && runCatching { LocalDate.parse(m.optString("due")) <= day }.getOrDefault(false)

    fun allowed(m: JSONObject, mode: String, day: LocalDate = LocalDate.now()): Boolean = when (mode) {
        "practice", "test" -> true
        "variant" -> m.optString("source").isNotBlank()
        "review" -> due(m, day)
        else -> false
    }

    // Android 的 JSONObject 接受未加引号的值；只允许扁平 JSON 字符串或布尔字段。
    private val field = Regex("""\s*"([a-z]+[0-9]*)"\s*:\s*(?:true|false|"(?:[^"\\\x00-\x1f]++|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*+")\s*([,}])""")

    internal fun parse(raw: String, vararg keys: String): JSONObject {
        val value = raw.trim()
        val invalid = "课程回复格式有误，请重试"
        require(value.length in 3..32000 && value.first() == '{' && value.last() == '}') { invalid }
        var pos = 1
        val names = mutableSetOf<String>()
        while (pos < value.length) {
            val match = field.matchAt(value, pos) ?: error(invalid)
            pos = match.range.last + 1
            require(names.add(match.groupValues[1]) && (match.groupValues[2] == "}") == (pos == value.length)) { invalid }
        }
        require(names == keys.toSet()) { invalid }
        return JSONObject(value)
    }

    private fun JSONObject.content(key: String, limit: Int = 2000): String {
        val value = (opt(key) as? String)?.trim().orEmpty()
        require(value.length in 1..limit) { "检验回复缺少有效内容，请重试" }
        return value
    }

    fun start(m: JSONObject, mode: String, raw: String, day: LocalDate = LocalDate.now(), parts: Int = 1,
              pilot: Boolean = false, requested: Long = System.currentTimeMillis()): JSONObject {
        require(parts == 1 || (mode == "test" && parts in listOf(3, 5)))
        require(!m.has("active") && allowed(m, mode, day)) { "当前不能开始这项检验" }
        val extra = if (pilot) (1..parts).map { "point$it" } + listOf("difficulty", "innovation") else emptyList()
        val question = parse(raw, "stem", *extra.toTypedArray())
        val stem = question.content("stem", 4000)
        val started = System.currentTimeMillis()
        require(stem != m.optString("last") && stem != m.optString("source")) { "题目重复，请重新出题" }
        return JSONObject(m.toString()).put("active", JSONObject().put("mode", mode).put("stem", stem).put("hints", JSONArray()).apply {
            put("session", java.util.UUID.randomUUID().toString())
            put("started", started).put("wait_ms", (started - requested).coerceAtLeast(0L))
            extra.forEach { put(it, question.content(it, 4000).take(80)) }
            if (parts > 1) put("parts", parts)
        })
    }

    fun hint(m: JSONObject, raw: String, requested: Long = System.currentTimeMillis()): JSONObject {
        val next = JSONObject(m.toString())
        val active = next.getJSONObject("active")
        val shown = active.getJSONArray("hints")
        require(active.getString("mode") == "practice" && shown.length() < hints.size) { "该题不提供更多提示" }
        active.put("hint_ms", active.optLong("hint_ms") + (System.currentTimeMillis() - requested).coerceAtLeast(0L))
        shown.put(parse(raw, "hint").content("hint"))
        return next
    }

    fun review(m: JSONObject, session: String, part: Int, action: String, cause: String = ""): JSONObject {
        require(session.isNotBlank() && part in 1..5 && action in setOf("dispute", "uphold", "pass", "fail", "void"))
        val next = JSONObject(m.toString())
        val row = next.optJSONArray("history")?.let { history ->
            (0 until history.length()).mapNotNull { history.optJSONObject(it) }.firstOrNull {
                it.optString("session") == session && it.optInt("part") == part
            }
        } ?: error("找不到这条检验记录，请刷新后重试")
        if (action == "dispute") {
            require(row.optString("review_state") !in setOf("争议中", "已作废"))
            row.put("review_state", "争议中").put("original_passed", row.optBoolean("passed"))
                .put("original_cause", row.optString("cause")).put("original_detail", row.optString("detail"))
                .remove("cause")
        } else {
            require(row.optString("review_state") == "争议中") { "请先冻结争议记录，再提交复核结果" }
            when (action) {
                "uphold" -> row.put("review_state", "已复核").put("passed", row.optBoolean("original_passed"))
                    .put("cause", row.optString("original_cause"))
                "pass" -> row.put("review_state", "已改判").put("passed", true).put("cause", "")
                "fail" -> {
                    row.put("review_state", "已改判").put("passed", false)
                        .put("cause", cause.takeIf { it in causes } ?: "待确认")
                    if (row.optString("cause") == "待确认") row.put("detail", "复核后确认未通过，错因待补充。")
                }
                "void" -> row.put("review_state", "已作废").put("excluded", "题目作废").put("cause", "")
            }
            listOf("original_passed", "original_cause", "original_detail").forEach(row::remove)
        }
        return recompute(next, row)
    }

    // 整场决定等级，分项独立计数。按原提交时间重放，避免复核旧题覆盖后续结果。
    private fun recompute(next: JSONObject, reviewed: JSONObject? = null): JSONObject {
        val groups = CourseProfile.sessions(next.optJSONArray("history"))
        val archived = CourseProfile.sessions(next.optJSONObject("archive")?.optJSONArray("records"))
        if (!next.has("baseline_level")) {
            next.put("baseline_level", next.optInt("level").takeIf { it in levels } ?: 0)
                .put("baseline_due", next.optString("due"))
            groups.mapNotNull { it.first().optLong("submitted").takeIf { t -> t > 0 } }
                .minOrNull()?.let { next.put("baseline_at", it) }
        }
        var level = next.optInt("baseline_level")
        var due = next.optString("baseline_due")
        val cutoff = next.optLong("baseline_at")
        var latestError: JSONObject? = null
        for (group in (archived + groups).sortedBy { it.first().optLong("submitted") }) {
            val first = group.first()
            if (first.has("submitted") && first.optLong("submitted") < cutoff) continue
            val valid = group.filterNot { it.optString("review_state") == "已作废" }
            if (valid.isEmpty()) continue
            for (row in valid) {
                if (!row.optBoolean("passed") && row.optString("stem").isNotBlank() &&
                    row.optString("review_state") != "争议中" && !row.has("excluded")) latestError = row
            }
            val pending = valid.any { it.optString("review_state") == "争议中" || it.has("excluded") }
            val passed = !pending && valid.all { it.optBoolean("passed") }
            if (first.has("session")) group.forEach { it.put("complete", passed) }
            if (pending) continue
            val mode = first.optString("mode")
            when {
                !passed -> if (group.size == 1) {
                    level = 0
                    due = ""
                }
                mode == "practice" -> level = maxOf(3, level)
                mode == "review" -> {
                    level = 6
                    due = ""
                }
                else -> {
                    level = maxOf(level, if (mode == "variant" && level >= 4) 5 else 4)
                    if (due.isBlank() && level < 6) {
                        due = runCatching { LocalDate.parse(first.getString("day")).plusDays(3).toString() }.getOrDefault("")
                    }
                }
            }
        }
        if (reviewed != null) {
            if (latestError != null) {
                next.put("source", latestError.optString("stem")).put("cause", latestError.optString("cause"))
                    .put("detail", latestError.optString("detail"))
            } else if (next.optString("source") == reviewed.optString("stem")) {
                next.put("source", "").put("cause", "").put("detail", "")
            }
        }
        val (pending, finished) = groups.dropLast(10).partition { group ->
            group.any { it.optString("review_state") == "争议中" }
        }
        if (finished.isNotEmpty()) {
            val archive = next.optJSONObject("archive") ?: JSONObject().also { next.put("archive", it) }
            // 旧档只有汇总值。保留这份基线，供桌面端重建归档时使用。
            if (!archive.has("legacy")) archive.put("legacy", JSONObject(archive.toString()).apply { remove("records") })
            val records = archive.optJSONArray("records") ?: JSONArray().also { archive.put("records", it) }
            for (group in finished) for (row in group) {
                CourseProfile.accumulate(archive, row)
                records.put(row)
            }
        }
        return next.put("level", level).put("due", due)
            .put("history", JSONArray((pending + groups.takeLast(10)).flatten()))
    }

    fun correct(m: JSONObject, cause: String): JSONObject {
        require(cause in causes && !m.has("active") && m.optString("source").isNotBlank())
        val previous = m.optString("cause")
        val next = JSONObject(m.toString()).put("cause", cause)
        val history = next.optJSONArray("history") ?: JSONArray()
        for (i in history.length() - 1 downTo 0) {
            val row = history.optJSONObject(i) ?: continue
            if (row.opt("passed") == false && !row.has("excluded") && row.optString("review_state") != "争议中") {
                row.put("cause", cause)
                return next
            }
        }
        // 最近一次错题已移出十条明细，纠正分类时只转移一笔归档计数。
        val counts = next.optJSONObject("archive")?.optJSONObject("causes") ?: return next
        val oldCount = counts.optInt(previous)
        if (previous != cause && previous in causes && oldCount > 0) {
            if (oldCount == 1) counts.remove(previous) else counts.put(previous, oldCount - 1)
            counts.put(cause, counts.optInt(cause) + 1)
        }
        return next
    }

    fun grade(m: JSONObject, raw: String, day: LocalDate = LocalDate.now(),
              submitted: Long = System.currentTimeMillis(), answer: String = ""): JSONObject {
        val active = m.getJSONObject("active")
        val mode = active.getString("mode")
        val count = active.getJSONArray("hints").length()
        require(allowed(m, mode, day) && count in 0..5 && (mode == "practice" || count == 0)) { "检验状态无效" }
        val parts = active.optInt("parts", 1)
        require(parts == 1 || (mode == "test" && parts in listOf(3, 5)))
        val keys = (1..parts).map { "part$it" }
        val result = if (parts == 1) parse(raw, "passed", "cause", "detail", "feedback")
            else parse(raw, *(keys + listOf("detail", "feedback")).toTypedArray())
        val outcomes = if (parts == 1) emptyList() else keys.map { key ->
            result.content(key).also { require(it in listOf("通过", "前问影响", "关键提示") || it in causes) { "分项判定无效，请重试" } }
        }
        if (outcomes.isNotEmpty()) {
            val failure = outcomes.lastOrNull { it in causes }
            result.put("passed", outcomes.all { it == "通过" }).put("cause", failure.orEmpty())
        }
        val passed = result.opt("passed") as? Boolean ?: error("缺少明确的判定，请重试")
        val cause = result.opt("cause") as? String ?: error("错因格式有误，请重试")
        val detail = result.opt("detail") as? String ?: error("诊断格式有误，请重试")
        require(if (passed) cause.isEmpty() && detail.isEmpty() else (cause in causes && detail.isNotBlank() || outcomes.isNotEmpty() && cause.isEmpty()) && detail.length <= 2000) {
            "判定与诊断不一致，请重试"
        }
        val stem = active.content("stem", 4000)
        val next = JSONObject(m.toString()).put("last", stem).put("feedback", result.content("feedback"))
        next.remove("active")
        if (!passed && cause.isNotEmpty()) next.put("cause", cause).put("detail", detail).put("source", stem)
        val history = next.optJSONArray("history") ?: JSONArray()
        val sid = active.optString("session").ifBlank { java.util.UUID.randomUUID().toString() }
        val wait = active.optLong("wait_ms") + active.optLong("hint_ms") + (System.currentTimeMillis() - submitted).coerceAtLeast(0L)
        val elapsed = (submitted - active.optLong("started", submitted) - active.optLong("hint_ms")).coerceAtLeast(0L)
        val marks = outcomes.ifEmpty { listOf(if (passed) "通过" else cause) }
        val labels = marks.mapIndexed { i, v ->
            val point = active.optString("point" + (i + 1))
            val row = JSONObject().put("day", day.toString()).put("mode", mode).put("hint", count)
                .put("session", sid).put("part", i + 1).put("complete", passed).put("submitted", submitted)
                .put("version", sid).put("review_state", "未复核")
                .put("passed", v == "通过").put("cause", if (v in causes) v else "")
                .put("stem", active.getString("stem")).put("answer", answer.take(8000)).put("detail", detail)
            if (point.isNotBlank()) row.put("point", point)
            for (key in listOf("difficulty", "innovation")) if (active.has(key)) row.put(key, active.getString(key))
            if (v == "前问影响" || v == "关键提示") row.put("excluded", v)
            if (i == 0) row.put("answer_ms", elapsed).put("wait_ms", wait)
            history.put(row)
            (i + 1).toString() + ". $point $v"
        }
        if (parts > 1 || active.has("point1")) {
            val summary = "分项结果 1 场、$parts 项、" + marks.count { it == "通过" } + " 项通过"
            val timing = "作答 " + elapsed / 1000 + " 秒 · 等待 " + wait / 1000 + " 秒"
            next.put("feedback", summary + "\n" + labels.joinToString("、") + "\n" + timing + "\n\n" + next.getString("feedback"))
        }
        return recompute(next.put("history", history))
    }
}
