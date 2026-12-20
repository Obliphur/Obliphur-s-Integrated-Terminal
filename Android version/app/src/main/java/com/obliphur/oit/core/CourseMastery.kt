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

    private val sharedFields = listOf("stem", "answer", "detail")

    // 仅合并与第一项相同的证据，保留分项独有的诊断。
    private fun evidence(groups: List<List<JSONObject>>, expand: Boolean) {
        for (group in groups) {
            if (group.size < 2) continue
            val first = group.firstOrNull { it.optInt("part") == 1 } ?: continue
            for (row in group) {
                if (row === first) continue
                val fields = row.optJSONArray("shared")?.strings().orEmpty()
                row.remove("shared")
                val shared = JSONArray()
                for (key in sharedFields) {
                    if (key in fields && !row.has(key) && first.has(key)) row.put(key, first.get(key))
                    if (!expand && row.has(key) && row.opt(key) == first.opt(key)) {
                        row.remove(key)
                        shared.put(key)
                    }
                }
                if (shared.length() > 0) row.put("shared", shared)
            }
        }
    }

    // 仅用于刚读取或复制的存档，避免旧版明细在同步时继续重复传输。
    fun compactEvidence(m: JSONObject?) {
        if (m == null) return
        evidence(CourseProfile.sessions(m.optJSONArray("history")), false)
        val archive = m.optJSONObject("archive") ?: return
        if (!archive.optBoolean("compact")) {
            evidence(CourseProfile.sessions(archive.optJSONArray("records")), false)
            archive.put("compact", true)
        }
    }

    fun expandedHistory(m: JSONObject): JSONArray {
        val history = m.optJSONArray("history")?.let { JSONArray(it.toString()) } ?: JSONArray()
        evidence(CourseProfile.sessions(history), true)
        return history
    }

    // 归档证据不可变，追加时只复制数组。复核和旧档迁移需要改写分项时才复制明细。
    private fun copyForUpdate(m: JSONObject, replay: Boolean = false): JSONObject {
        val data = JSONObject()
        m.keys().forEach { if (it != "archive") data.put(it, m.get(it)) }
        val next = JSONObject(data.toString())
        val old = m.optJSONObject("archive") ?: return next
        val archive = CourseProfile.totals(old)
        old.optJSONObject("legacy")?.let { archive.put("legacy", it) }
        val records = old.optJSONArray("records") ?: JSONArray()
        if (replay || !old.optBoolean("compact")) {
            val copy = JSONArray(records.toString())
            evidence(CourseProfile.sessions(copy), replay)
            archive.put("records", copy)
        } else archive.put("records", records)
        return next.put("archive", archive.put("compact", true))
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
        return copyForUpdate(m).put("active", JSONObject().put("mode", mode).put("stem", stem).put("hints", JSONArray()).apply {
            put("session", java.util.UUID.randomUUID().toString())
            put("started", started).put("wait_ms", (started - requested).coerceAtLeast(0L))
            extra.forEach { put(it, question.content(it, 4000).take(80)) }
            if (parts > 1) put("parts", parts)
        })
    }

    fun hint(m: JSONObject, raw: String, requested: Long = System.currentTimeMillis()): JSONObject {
        val next = copyForUpdate(m)
        val active = next.getJSONObject("active")
        val shown = active.getJSONArray("hints")
        require(active.getString("mode") == "practice" && shown.length() < hints.size) { "该题不提供更多提示" }
        active.put("hint_ms", active.optLong("hint_ms") + (System.currentTimeMillis() - requested).coerceAtLeast(0L))
        shown.put(parse(raw, "hint").content("hint"))
        return next
    }

    fun review(m: JSONObject, session: String, part: Int, action: String, cause: String = ""): JSONObject {
        require(session.isNotBlank() && part in 1..5 && action in setOf("dispute", "uphold", "pass", "fail", "void"))
        val next = copyForUpdate(m, replay = true)
        evidence(CourseProfile.sessions(next.optJSONArray("history")), true)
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
    private fun recompute(next: JSONObject, reviewed: JSONObject? = null, append: Boolean = false): JSONObject {
        val groups = CourseProfile.sessions(next.optJSONArray("history"))
        val archived = if (append) emptyList() else CourseProfile.sessions(next.optJSONObject("archive")?.optJSONArray("records"))
        if (!next.has("baseline_level")) {
            next.put("baseline_level", next.optInt("level").takeIf { it in levels } ?: 0)
                .put("baseline_due", next.optString("due"))
            groups.mapNotNull { it.first().optLong("submitted").takeIf { t -> t > 0 } }
                .minOrNull()?.let { next.put("baseline_at", it) }
        }
        var level = next.optInt(if (append) "level" else "baseline_level")
        var due = next.optString(if (append) "due" else "baseline_due")
        val cutoff = next.optLong("baseline_at")
        var latestError: JSONObject? = null
        val attempts = if (append) groups.takeLast(1) else (archived + groups).sortedBy { it.first().optLong("submitted") }
        for (group in attempts) {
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
        evidence(groups, false)
        if (!append) evidence(archived, false)
        val (pending, finished) = groups.dropLast(10).partition { group ->
            group.any { it.optString("review_state") == "争议中" }
        }
        if (finished.isNotEmpty()) {
            val archive = next.optJSONObject("archive") ?: JSONObject().also { next.put("archive", it) }
            // 旧档只有汇总值。保留这份基线，供桌面端重建归档时使用。
            if (!archive.has("legacy")) archive.put("legacy", CourseProfile.totals(archive))
            val records = JSONArray(archive.optJSONArray("records")?.objects().orEmpty())
            archive.put("records", records).put("compact", true)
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
        val next = copyForUpdate(m).put("cause", cause).put("detail", "")
        val history = next.optJSONArray("history") ?: JSONArray()
        for (i in history.length() - 1 downTo 0) {
            val row = history.optJSONObject(i) ?: continue
            if (row.opt("passed") == false && !row.has("excluded") && row.optString("review_state") != "争议中") {
                row.put("cause", cause)
                return next
            }
        }
        // 更正归档明细，同时更新汇总。只有找不到明细时才调整旧档基线。
        val archive = next.optJSONObject("archive") ?: return next
        val records = archive.optJSONArray("records")?.objects().orEmpty()
        val index = records.indexOfLast { !it.optBoolean("passed") && !it.has("excluded") &&
            it.optString("review_state") != "争议中" && it.optString("cause") == previous }
        if (index >= 0) {
            val updated = JSONArray(records)
            updated.put(index, JSONObject(records[index].toString()).put("cause", cause))
            archive.put("records", updated)
        } else archive.optJSONObject("legacy")?.let { archive.put("legacy", JSONObject(it.toString())) }
        val totals = if (index >= 0) listOf(archive) else listOfNotNull(archive, archive.optJSONObject("legacy"))
        for (stats in totals) {
            val counts = stats.optJSONObject("causes") ?: continue
            val oldCount = counts.optInt(previous)
            if (previous != cause && previous in causes && oldCount > 0) {
                if (oldCount == 1) counts.remove(previous) else counts.put(previous, oldCount - 1)
                counts.put(cause, counts.optInt(cause) + 1)
            }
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
        val sid = active.optString("session").ifBlank { java.util.UUID.randomUUID().toString() }
        val append = m.optJSONArray("history")?.objects().orEmpty().all {
            it.optString("session") != sid && it.optLong("submitted") <= submitted
        }
        val next = copyForUpdate(m, replay = !append).put("last", stem).put("feedback", result.content("feedback"))
        next.remove("active")
        if (!passed && cause.isNotEmpty()) next.put("cause", cause).put("detail", detail).put("source", stem)
        val history = next.optJSONArray("history") ?: JSONArray()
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
        return recompute(next.put("history", history), append = append)
    }
}
