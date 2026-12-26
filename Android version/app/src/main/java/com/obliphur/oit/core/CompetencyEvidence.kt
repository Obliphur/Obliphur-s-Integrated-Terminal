package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.UUID
import kotlin.math.roundToLong

/** 训练会话、证据记录、改判失效标记、跨端合并与能力画像计算。 */
object CompetencyEvidence {
    private val VALID_MODES = setOf("smart", "practice", "independent")
    private val VALID_SCOPES = setOf("chapter", "chapters", "subject", "ability", "diagnosis")
    private val VALID_QTYPES = setOf("normal", "composite", "extended", "auto")
    private val VALID_EFF_MODES = setOf("test", "practice", "variant", "review")

    private fun cloneObj(src: JSONObject): JSONObject = JSONObject(src.toString())

    private fun round2(v: Double): Double = (v * 100.0).roundToLong() / 100.0

    private fun newId(prefix: String): String =
        "${prefix}_${UUID.randomUUID().toString().replace("-", "").take(12)}"

    /** 确保 competency 根节点包含全部五个顶层映射。 */
    fun ensureComp(comp: JSONObject): JSONObject {
        for (k in listOf("frameworks", "sessions", "evidence", "reports", "legacy_archive")) {
            if (comp.optJSONObject(k) == null) comp.put(k, JSONObject())
        }
        return comp
    }

    /** 根据 epoch 毫秒与时区返回本地日期字符串 YYYY-MM-DD。 */
    fun localDayFromMs(tsMs: Long, zoneId: ZoneId = ZoneId.systemDefault()): String =
        Instant.ofEpochMilli(tsMs).atZone(zoneId).toLocalDate().toString()

    /** 将可能跨零点的活跃时间段 [startMs, endMs] 拆分到各本地日期 -> 毫秒。 */
    fun splitActiveSpansByDay(spans: JSONArray, zoneId: ZoneId = ZoneId.systemDefault()): Map<String, Long> {
        val out = linkedMapOf<String, Long>()
        for (i in 0 until spans.length()) {
            val pair = spans.optJSONArray(i) ?: continue
            val start = pair.optLong(0, 0L)
            val end = pair.optLong(1, 0L)
            if (start <= 0L || end <= start) continue
            var cur = start
            while (cur < end) {
                val curDate = Instant.ofEpochMilli(cur).atZone(zoneId).toLocalDate()
                val nextMidnight = curDate.plusDays(1).atStartOfDay(zoneId).toInstant().toEpochMilli()
                val segEnd = minOf(end, nextMidnight)
                if (segEnd <= cur) break
                val key = curDate.toString()
                out[key] = (out[key] ?: 0L) + (segEnd - cur)
                cur = segEnd
            }
        }
        return out
    }

    /** 创建新的训练会话对象。 */
    fun newSession(
        courseId: String,
        deviceId: String = "",
        mode: String = "smart",
        scope: String = "subject",
        scopeIds: List<String> = emptyList(),
        questionType: String = "auto",
        difficultyRange: Pair<Int, Int> = 20 to 80,
        noveltyRange: Pair<Int, Int> = 20 to 80,
        budgetQuestions: Int = 0,
        budgetMinutes: Int = 0,
        startedAtMs: Long = System.currentTimeMillis(),
        id: String = "",
    ): JSONObject {
        val dLow = difficultyRange.first.coerceIn(0, 100)
        val dHigh = difficultyRange.second.coerceIn(dLow, 100)
        val nLow = noveltyRange.first.coerceIn(0, 100)
        val nHigh = noveltyRange.second.coerceIn(nLow, 100)
        return JSONObject()
            .put("id", id.ifBlank { newId("ses") })
            .put("course_id", courseId)
            .put("device_id", deviceId)
            .put("mode", mode.takeIf { it in VALID_MODES } ?: "smart")
            .put("scope", scope.takeIf { it in VALID_SCOPES } ?: "subject")
            .put("scope_ids", JSONArray(scopeIds.filter { it.isNotBlank() }.distinct()))
            .put("question_type", questionType.takeIf { it in VALID_QTYPES } ?: "auto")
            .put("difficulty_range", JSONArray().put(dLow).put(dHigh))
            .put("novelty_range", JSONArray().put(nLow).put(nHigh))
            .put("budget_questions", budgetQuestions.coerceAtLeast(0))
            .put("budget_minutes", budgetMinutes.coerceAtLeast(0))
            .put("started_at", startedAtMs)
            .put("ended_at", 0L)
            .put("active_spans", JSONArray())
            .put("current_question", JSONObject.NULL)
            .put("question_ids", JSONArray())
            .put("converted_question_ids", JSONArray())
            .put("updated_at", startedAtMs)
    }

    /** 记录一段活跃作答时间（去重）。 */
    fun recordActiveSpan(session: JSONObject, startMs: Long, endMs: Long): Boolean {
        if (startMs <= 0L || endMs <= startMs) return false
        val spans = session.optJSONArray("active_spans") ?: JSONArray().also { session.put("active_spans", it) }
        for (i in 0 until spans.length()) {
            val pair = spans.optJSONArray(i) ?: continue
            if (pair.optLong(0) == startMs && pair.optLong(1) == endMs) return false
        }
        spans.put(JSONArray().put(startMs).put(endMs))
        val now = maxOf(session.optLong("updated_at", 0L), endMs, System.currentTimeMillis())
        session.put("updated_at", now)
        return true
    }

    /** 仅将指定题目转为练习模式，绝不修改整个会话模式。 */
    fun convertQuestionToPractice(session: JSONObject, questionId: String): Boolean {
        val qid = questionId.trim()
        if (qid.isEmpty()) return false
        val converted = session.optJSONArray("converted_question_ids")
            ?: JSONArray().also { session.put("converted_question_ids", it) }
        val existing = converted.strings()
        var changed = false
        if (qid !in existing) {
            converted.put(qid)
            changed = true
        }
        val curQ = session.optJSONObject("current_question")
        if (curQ != null && (curQ.optString("id") == qid || curQ.optString("question_id") == qid)) {
            if (!curQ.optBoolean("converted_to_practice", false)) {
                curQ.put("converted_to_practice", true)
                changed = true
            }
        }
        if (changed) {
            session.put("updated_at", maxOf(session.optLong("updated_at", 0L) + 1L, System.currentTimeMillis()))
        }
        return changed
    }

    /** 结束训练会话。 */
    fun finishSession(session: JSONObject, endedAtMs: Long = System.currentTimeMillis()): JSONObject {
        session.put("ended_at", endedAtMs)
        session.put("updated_at", maxOf(session.optLong("updated_at", 0L), endedAtMs))
        return session
    }

    /** 将证据对象规范化为统一共享 JSON 结构。 */
    fun normalizeEvidence(item: JSONObject, zoneId: ZoneId = ZoneId.systemDefault()): JSONObject {
        val id = item.optString("id").trim().ifEmpty { newId("ev") }
        val questionId = item.optString("question_id").trim().ifEmpty { id }
        val submittedAt = item.optLong("submitted_at", 0L).let {
            if (it > 0L) it else System.currentTimeMillis()
        }
        val submittedDay = item.optString("submitted_day").trim().ifEmpty {
            localDayFromMs(submittedAt, zoneId)
        }
        val mode = item.optString("mode").trim().takeIf { it in VALID_MODES } ?: "practice"
        val converted = item.optBoolean("converted_to_practice", false)
        val assisted = item.optBoolean("assisted", false)
        val rawEff = item.optString("effective_mode").trim()
        val effectiveMode = if (rawEff in VALID_EFF_MODES) {
            rawEff
        } else if (assisted || converted || mode == "practice") {
            "practice"
        } else {
            "test"
        }
        val kps = item.optJSONArray("knowledge_points")?.strings().orEmpty()
            .map { it.trim() }.filter { it.isNotEmpty() }.distinct()
        val rawTarget = item.optString("target_level").trim().uppercase()
        val targetLevel = if (rawTarget in CompetencyFramework.LEVELS) rawTarget else ""

        val out = JSONObject()
            .put("id", id)
            .put("session_id", item.optString("session_id").trim())
            .put("question_id", questionId)
            .put("part_index", item.optInt("part_index", 0).coerceAtLeast(0))
            .put("part_count", item.optInt("part_count", 1).coerceAtLeast(1))
            .put("course_id", item.optString("course_id").trim())
            .put("chapter_id", item.optString("chapter_id").trim())
            .put("lesson_id", item.optString("lesson_id").trim())
            .put("ability_id", item.optString("ability_id").trim())
            .put("dimension_id", item.optString("dimension_id").trim())
            .put("knowledge_points", JSONArray(kps))
            .put("difficulty", item.optInt("difficulty", 50).coerceIn(0, 100))
            .put("novelty", item.optInt("novelty", 50).coerceIn(0, 100))
            .put("mode", mode)
            .put("effective_mode", effectiveMode)
            .put("assisted", assisted)
            .put("hint_count", item.optInt("hint_count", 0).coerceAtLeast(0))
            .put("converted_to_practice", converted)
            .put("passed", item.optBoolean("passed", false))
            .put("cause", item.optString("cause").trim())
            .put("evidence_text", item.optString("evidence_text").trim())
            .put("context_tag", item.optString("context_tag").trim())
            .put("submitted_at", submittedAt)
            .put("submitted_day", submittedDay)
            .put("rev", item.optLong("rev", 1L).coerceAtLeast(1L))
            .put("original_passed", if (item.has("original_passed") && !item.isNull("original_passed")) item.optBoolean("original_passed") else JSONObject.NULL)
            .put("original_cause", if (item.has("original_cause") && !item.isNull("original_cause")) item.optString("original_cause") else JSONObject.NULL)
            .put("original_evidence_text", if (item.has("original_evidence_text") && !item.isNull("original_evidence_text")) item.optString("original_evidence_text") else JSONObject.NULL)
            .put("voided", item.optBoolean("voided", false))
            .put("device_id", item.optString("device_id").trim())
            .put("framework_version", item.optInt("framework_version", 0).coerceAtLeast(0))
            .put("target_level", targetLevel)
            .put("due_day", item.optString("due_day").trim())
            .apply {
                val ansMs = item.optLong("answer_ms", 0L)
                if (ansMs > 0L) put("answer_ms", ansMs)
                val strat = item.optString("teaching_strategy").trim().take(48)
                if (strat.isNotEmpty()) put("teaching_strategy", strat)
            }
        return out
    }

    /** 校验所有报告引用的证据版本/状态；若证据已改判、作废或变更，则仅标记 stale_by_regrade=true，保留原点评。 */
    fun markStaleReports(comp: JSONObject): List<String> {
        ensureComp(comp)
        val evMap = comp.getJSONObject("evidence")
        val repMap = comp.getJSONObject("reports")
        val newlyStale = mutableListOf<String>()
        val keys = repMap.keys()
        while (keys.hasNext()) {
            val rid = keys.next()
            val rep = repMap.optJSONObject(rid) ?: continue
            val citedRevs = rep.optJSONObject("cited_evidence_revs") ?: JSONObject()
            val citedIds = rep.optJSONArray("cited_evidence_ids")?.strings().orEmpty()
            val allIds = (citedRevs.keys().asSequence().toList() + citedIds).distinct()
            var stale = false
            for (eid in allIds) {
                val ev = evMap.optJSONObject(eid)
                if (ev == null) {
                    stale = true
                    break
                }
                val citedRev = if (citedRevs.has(eid)) citedRevs.optLong(eid, 1L) else 1L
                val curRev = ev.optLong("rev", 1L)
                if (curRev > citedRev) {
                    stale = true
                    break
                }
                // 兼容未显式递增 rev 的直接改判/作废字段修改
                if (citedRev <= 1L && ev.has("original_passed") && !ev.isNull("original_passed")) {
                    val passedChanged = ev.optBoolean("passed") != ev.optBoolean("original_passed")
                    val causeChanged = ev.has("original_cause") && !ev.isNull("original_cause") &&
                        ev.optString("cause") != ev.optString("original_cause")
                    if (ev.optBoolean("voided") || passedChanged || causeChanged) {
                        stale = true
                        break
                    }
                }
            }
            if (stale && !rep.optBoolean("stale_by_regrade", false)) {
                rep.put("stale_by_regrade", true)
                newlyStale.add(rid)
            }
        }
        return newlyStale
    }

    /** 写入或更新证据（按 id 去重，较高 rev 胜出），并刷新受影响报告的过期标记。 */
    fun upsertEvidence(comp: JSONObject, item: JSONObject): Pair<Boolean, List<String>> {
        ensureComp(comp)
        val normalized = normalizeEvidence(item)
        val id = normalized.getString("id")
        val evMap = comp.getJSONObject("evidence")
        val existing = evMap.optJSONObject(id)
        if (existing != null && normalized.getLong("rev") <= existing.optLong("rev", 1L)) {
            return false to emptyList()
        }
        evMap.put(id, normalized)
        val stale = markStaleReports(comp)
        return true to stale
    }

    /** 对已有证据执行改判或作废：首次改判保存 original_*，递增 rev，保留原提交时间与日期。 */
    fun regradeEvidence(
        comp: JSONObject,
        evidenceId: String,
        passed: Boolean? = null,
        cause: String? = null,
        evidenceText: String? = null,
        voided: Boolean? = null,
    ): JSONObject? {
        ensureComp(comp)
        val ev = comp.getJSONObject("evidence").optJSONObject(evidenceId) ?: return null
        if (!ev.has("original_passed") || ev.isNull("original_passed")) {
            ev.put("original_passed", ev.optBoolean("passed", false))
            ev.put("original_cause", ev.optString("cause"))
            ev.put("original_evidence_text", ev.optString("evidence_text"))
        }
        val origSubmittedAt = ev.optLong("submitted_at")
        val origSubmittedDay = ev.optString("submitted_day")
        if (passed != null) ev.put("passed", passed)
        if (cause != null) ev.put("cause", cause.trim())
        if (evidenceText != null) ev.put("evidence_text", evidenceText.trim())
        if (voided != null) ev.put("voided", voided)
        ev.put("submitted_at", origSubmittedAt)
        ev.put("submitted_day", origSubmittedDay)
        ev.put("rev", ev.optLong("rev", 1L) + 1L)
        markStaleReports(comp)
        return ev
    }

    /** 合并能力框架：版本号较高者胜出（同版本取较新的 generated_at）。 */
    fun mergeFramework(existing: JSONObject?, incoming: JSONObject): JSONObject {
        if (existing == null) return cloneObj(incoming)
        val ev = existing.optInt("version", 0)
        val iv = incoming.optInt("version", 0)
        return when {
            iv > ev -> cloneObj(incoming)
            iv < ev -> cloneObj(existing)
            incoming.optString("generated_at") > existing.optString("generated_at") -> cloneObj(incoming)
            else -> cloneObj(existing)
        }
    }

    /** 合并证据映射：按 id 去重，rev 较高者胜出。 */
    fun mergeEvidenceMap(local: JSONObject, remote: JSONObject): JSONObject {
        val out = JSONObject()
        val ids = (local.keys().asSequence().toList() + remote.keys().asSequence().toList()).distinct()
        for (id in ids) {
            val l = local.optJSONObject(id)
            val r = remote.optJSONObject(id)
            val chosen = when {
                l == null && r != null -> r
                r == null && l != null -> l
                l != null && r != null -> {
                    val lRev = l.optLong("rev", 1L)
                    val rRev = r.optLong("rev", 1L)
                    if (rRev > lRev) {
                        val merged = cloneObj(r)
                        for (origKey in listOf("original_passed", "original_cause", "original_evidence_text")) {
                            if (!merged.has(origKey) && l.has(origKey)) merged.put(origKey, l.opt(origKey))
                        }
                        merged
                    } else l
                }
                else -> continue
            }
            out.put(id, cloneObj(chosen))
        }
        return out
    }

    /** 合并训练会话映射：取最新 updated_at，活跃时间段与题号集合取去重并集。 */
    fun mergeSessionsMap(local: JSONObject, remote: JSONObject): JSONObject {
        val out = JSONObject()
        val ids = (local.keys().asSequence().toList() + remote.keys().asSequence().toList()).distinct()
        for (id in ids) {
            val l = local.optJSONObject(id)
            val r = remote.optJSONObject(id)
            if (l == null && r != null) { out.put(id, cloneObj(r)); continue }
            if (r == null && l != null) { out.put(id, cloneObj(l)); continue }
            if (l == null || r == null) continue

            val base = if (r.optLong("updated_at", 0L) > l.optLong("updated_at", 0L)) cloneObj(r) else cloneObj(l)
            val rawSpans = mutableListOf<Pair<Long, Long>>()
            for (src in listOf(l, r)) {
                val arr = src.optJSONArray("active_spans") ?: continue
                for (i in 0 until arr.length()) {
                    val p = arr.optJSONArray(i) ?: continue
                    val s = p.optLong(0, 0L)
                    val e = p.optLong(1, 0L)
                    if (s > 0L && e > s) rawSpans.add(s to e)
                }
            }
            val mergedList = mutableListOf<Pair<Long, Long>>()
            for ((s, e) in rawSpans.sortedWith(compareBy<Pair<Long, Long>>({ it.first }, { it.second }))) {
                val prev = mergedList.lastOrNull()
                if (prev != null && s <= prev.second) {
                    mergedList[mergedList.lastIndex] = prev.first to maxOf(prev.second, e)
                } else {
                    mergedList.add(s to e)
                }
            }
            val mergedSpans = JSONArray()
            mergedList.forEach { (s, e) ->
                mergedSpans.put(JSONArray().put(s).put(e))
            }
            base.put("active_spans", mergedSpans)

            val qids = (l.optJSONArray("question_ids")?.strings().orEmpty() +
                r.optJSONArray("question_ids")?.strings().orEmpty()).filter { it.isNotBlank() }.distinct()
            base.put("question_ids", JSONArray(qids))

            val convIds = (l.optJSONArray("converted_question_ids")?.strings().orEmpty() +
                r.optJSONArray("converted_question_ids")?.strings().orEmpty()).filter { it.isNotBlank() }.distinct()
            base.put("converted_question_ids", JSONArray(convIds))

            base.put("ended_at", maxOf(l.optLong("ended_at", 0L), r.optLong("ended_at", 0L)))
            base.put("updated_at", maxOf(l.optLong("updated_at", 0L), r.optLong("updated_at", 0L)))
            // 教学过程核心字段不可变，同过程 ID 的 question_ids 按并集合并。
            val episodes = JSONObject()
            for (source in listOf(l, r)) {
                val records = source.optJSONObject("teaching_episodes") ?: continue
                records.keys().forEach { key ->
                    val ep = records.optJSONObject(key) ?: return@forEach
                    val prev = episodes.optJSONObject(key)
                    if (prev == null) {
                        episodes.put(key, cloneObj(ep))
                    } else {
                        val mergedQ = (prev.optJSONArray("question_ids")?.let { a -> (0 until a.length()).map { a.optString(it) } }.orEmpty() +
                            ep.optJSONArray("question_ids")?.let { a -> (0 until a.length()).map { a.optString(it) } }.orEmpty())
                            .map { it.trim() }.filter { it.isNotEmpty() }.toSortedSet()
                        prev.put("question_ids", JSONArray(mergedQ))
                    }
                }
            }
            if (episodes.length() > 0) base.put("teaching_episodes", episodes)
            out.put(id, base)
        }
        return out
    }

    private fun reportCreatedKey(rep: JSONObject): String {
        val raw = rep.opt("created_at") ?: return ""
        return when (raw) {
            is Number -> raw.toLong().toString().padStart(16, '0')
            else -> raw.toString()
        }
    }

    /** 合并报告映射：取最新 created_at，stale_by_regrade 做单调 OR。 */
    fun mergeReportsMap(local: JSONObject, remote: JSONObject): JSONObject {
        val out = JSONObject()
        val ids = (local.keys().asSequence().toList() + remote.keys().asSequence().toList()).distinct()
        for (id in ids) {
            val l = local.optJSONObject(id)
            val r = remote.optJSONObject(id)
            if (l == null && r != null) { out.put(id, cloneObj(r)); continue }
            if (r == null && l != null) { out.put(id, cloneObj(l)); continue }
            if (l == null || r == null) continue

            val merged = if (reportCreatedKey(r) > reportCreatedKey(l)) cloneObj(r) else cloneObj(l)
            merged.put("stale_by_regrade", l.optBoolean("stale_by_regrade", false) || r.optBoolean("stale_by_regrade", false))
            out.put(id, merged)
        }
        return out
    }

    private data class Observation(
        val questionId: String,
        val abilityId: String,
        val passed: Boolean,
        val assisted: Boolean,
        val effectiveMode: String,
        val submittedAt: Long,
        val submittedDay: String,
        val contextTag: String,
        val levelRank: Int,
        val partCountRecorded: Int,
        val evidenceIds: List<String>,
    )

    private fun isAssistedEvidence(ev: JSONObject): Boolean =
        ev.optBoolean("assisted", false) ||
            ev.optBoolean("converted_to_practice", false) ||
            ev.optString("effective_mode") == "practice"

    /** 计算能力画像；endDay 仅截断未来数据（as_of_ms），切换「今日」不会丢失历史已确认能力。 */
    fun computeProfile(
        comp: JSONObject,
        courseId: String,
        startDay: String = "",
        endDay: String = "",
        chapterId: String = "",
        zoneId: ZoneId = ZoneId.systemDefault(),
    ): JSONObject {
        ensureComp(comp)
        val fwMap = comp.getJSONObject("frameworks")
        val evMap = comp.getJSONObject("evidence")

        if (courseId == "all") {
            val courseIds = linkedSetOf<String>()
            fwMap.keys().forEach { courseIds.add(it) }
            evMap.keys().forEach { k ->
                evMap.optJSONObject(k)?.optString("course_id")?.takeIf { it.isNotBlank() }?.let { courseIds.add(it) }
            }
            comp.getJSONObject("sessions").keys().forEach { k ->
                comp.getJSONObject("sessions").optJSONObject(k)?.optString("course_id")?.takeIf { it.isNotBlank() }?.let { courseIds.add(it) }
            }
            val subjects = JSONArray()
            for (cid in courseIds.sorted()) {
                val p = computeProfile(comp, cid, startDay, endDay, chapterId, zoneId)
                subjects.put(
                    JSONObject()
                        .put("course_id", cid)
                        .put("framework_version", p.optInt("framework_version", 1))
                        .put("tested_abilities", p.optInt("tested_abilities", 0))
                        .put("total_abilities", p.optInt("total_abilities", 0))
                        .put("confirmed_abilities", p.optInt("confirmed_abilities", 0))
                        .put("coverage_ratio", p.optDouble("coverage_ratio", 0.0))
                        .put("valid_axes_count", p.optInt("valid_axes_count", 0))
                        .put("use_list_fallback", p.optBoolean("use_list_fallback", true)),
                )
            }
            return JSONObject()
                .put("course_id", "all")
                .put("start_day", startDay)
                .put("end_day", endDay)
                .put("subjects", subjects)
        }

        val fw = fwMap.optJSONObject(courseId) ?: return JSONObject()
            .put("course_id", courseId)
            .put("framework_missing", true)
            .put("framework_version", 0)
            .put("start_day", startDay)
            .put("end_day", endDay)
            .put("chapter_id", chapterId)
            .put("dimensions", JSONArray())
            .put("tested_abilities", 0)
            .put("total_abilities", 0)
            .put("confirmed_abilities", 0)
            .put("coverage_ratio", 0.0)
            .put("valid_axes_count", 0)
            .put("use_list_fallback", true)
        val chapterTargets = fw.optJSONObject("chapter_targets") ?: JSONObject()
        val asOfMs = if (endDay.isNotBlank()) {
            runCatching {
                LocalDate.parse(endDay).plusDays(1).atStartOfDay(zoneId).toInstant().toEpochMilli() - 1L
            }.getOrDefault(Long.MAX_VALUE)
        } else {
            Long.MAX_VALUE
        }

        // 过滤有效证据：仅排除作废及晚于 as_of_ms/endDay 的未来记录，保留全部历史积累
        val grouped = linkedMapOf<Pair<String, String>, MutableList<JSONObject>>()
        val evKeys = evMap.keys()
        while (evKeys.hasNext()) {
            val ev = evMap.optJSONObject(evKeys.next()) ?: continue
            if (ev.optBoolean("voided", false)) continue
            if (ev.optString("course_id") != courseId) continue
            if (chapterId.isNotBlank() && ev.optString("chapter_id") != chapterId) continue
            val day = ev.optString("submitted_day").trim()
            val ts = ev.optLong("submitted_at", 0L)
            if (endDay.isNotBlank()) {
                if (day.isNotEmpty()) {
                    if (day > endDay) continue
                } else if (ts > asOfMs) {
                    continue
                }
            }
            val qid = ev.optString("question_id").trim().ifEmpty { ev.optString("id") }
            val aid = ev.optString("ability_id").trim()
            if (aid.isEmpty()) continue
            grouped.getOrPut(qid to aid) { mutableListOf() }.add(ev)
        }

        // 将同一 (question_id, ability_id) 的多个小问归并成 1 次观察
        val obsByAbility = mutableMapOf<String, MutableList<Observation>>()
        for ((key, parts) in grouped) {
            val (qid, aid) = key
            val allPassed = parts.all { it.optBoolean("passed", false) }
            val anyAssisted = parts.any { isAssistedEvidence(it) }
            val effMode = when {
                anyAssisted -> "practice"
                parts.any { it.optString("effective_mode") == "review" } -> "review"
                parts.any { it.optString("effective_mode") == "variant" } -> "variant"
                else -> "test"
            }
            val maxTs = parts.maxOf { it.optLong("submitted_at", 0L) }
            val maxDay = parts.mapNotNull {
                val d = it.optString("submitted_day").trim()
                if (d.isNotEmpty()) d else if (it.optLong("submitted_at", 0L) > 0L) localDayFromMs(it.optLong("submitted_at"), zoneId) else null
            }.maxOrNull().orEmpty()
            val ctx = parts.map { it.optString("context_tag").trim() }.firstOrNull { it.isNotEmpty() } ?: qid
            val levelRank = parts.maxOf { part ->
                val explicit = CompetencyFramework.levelRank(part.optString("target_level"))
                if (explicit > 0) explicit else {
                    val ch = part.optString("chapter_id")
                    val chTgt = CompetencyFramework.levelRank(chapterTargets.optJSONObject(ch)?.optString("target_level"))
                    if (chTgt > 0) chTgt else 2
                }
            }
            val obs = Observation(
                questionId = qid,
                abilityId = aid,
                passed = allPassed,
                assisted = anyAssisted,
                effectiveMode = effMode,
                submittedAt = maxTs,
                submittedDay = maxDay,
                contextTag = ctx,
                levelRank = levelRank,
                partCountRecorded = parts.size,
                evidenceIds = parts.map { it.optString("id") },
            )
            obsByAbility.getOrPut(aid) { mutableListOf() }.add(obs)
        }

        val dimensionsOut = JSONArray()
        var totalAbilities = 0
        var testedAbilities = 0
        var confirmedAbilities = 0
        var validAxesCount = 0

        val dims = fw.optJSONArray("dimensions") ?: JSONArray()
        for (i in 0 until dims.length()) {
            val dim = dims.optJSONObject(i) ?: continue
            val did = dim.optString("id")
            val subs = dim.optJSONArray("sub_abilities") ?: JSONArray()
            val subOut = JSONArray()
            var dimTested = 0
            var scoreSum = 0.0

            for (j in 0 until subs.length()) {
                val ab = subs.optJSONObject(j) ?: continue
                val aid = ab.optString("id")
                totalAbilities += 1
                val obsList = obsByAbility[aid].orEmpty()
                    .sortedWith(compareBy<Observation>({ it.submittedAt }, { it.submittedDay }, { it.questionId }))
                val independentObs = obsList.filter { !it.assisted && it.effectiveMode != "practice" }
                val assistedObs = obsList.filter { it.assisted || it.effectiveMode == "practice" }

                var prelimRank = 0
                var confirmedRank = 0
                for (r in 1..5) {
                    val passesR = independentObs.filter { it.passed && it.levelRank >= r }
                    val distinctContexts = passesR.map { it.contextTag }.distinct()
                    val prelimOk = if (r == 1) {
                        passesR.isNotEmpty() || assistedObs.any { it.passed }
                    } else {
                        passesR.isNotEmpty()
                    }
                    if (prelimOk) prelimRank = r

                    val confirmedOk = when {
                        r in 1..4 -> distinctContexts.size >= 2
                        r == 5 -> {
                            val firstPassDay = passesR.map { it.submittedDay }.filter { it.isNotEmpty() }.minOrNull()
                            val hasDelayedReview = firstPassDay != null && passesR.any {
                                it.effectiveMode == "review" && it.submittedDay.isNotEmpty() && it.submittedDay > firstPassDay
                            }
                            distinctContexts.size >= 2 && hasDelayedReview
                        }
                        else -> false
                    }
                    if (confirmedOk) confirmedRank = r
                }

                // 统计最近连续独立失误次数（不立即抹掉已确认等级，仅转状态为待复验）
                var trailingFails = 0
                for (k in independentObs.indices.reversed()) {
                    if (!independentObs[k].passed) trailingFails += 1 else break
                }
                val anyFail = obsList.any { !it.passed }
                val status = when {
                    obsList.isEmpty() -> "待测"
                    trailingFails >= 2 -> "待复验"
                    confirmedRank > 0 -> "已确认"
                    anyFail -> "有失误记录"
                    else -> "待复验"
                }

                val abilityScore: Any = if (obsList.isEmpty()) {
                    JSONObject.NULL
                } else {
                    dimTested += 1
                    testedAbilities += 1
                    val s = if (confirmedRank > 0) confirmedRank.toDouble() else prelimRank.toDouble()
                    scoreSum += s
                    round2(s)
                }
                if (confirmedRank > 0) confirmedAbilities += 1

                val hasEvidenceInPeriod = if (startDay.isNotBlank() || endDay.isNotBlank()) {
                    obsList.any { o ->
                        (startDay.isBlank() || o.submittedDay >= startDay) &&
                            (endDay.isBlank() || o.submittedDay <= endDay)
                    }
                } else {
                    obsList.isNotEmpty()
                }

                subOut.put(
                    JSONObject()
                        .put("id", aid)
                        .put("name", ab.optString("name"))
                        .put("dimension_id", did)
                        .put("status", status)
                        .put("preliminary_level", CompetencyFramework.rankToLevel(prelimRank))
                        .put("confirmed_level", CompetencyFramework.rankToLevel(confirmedRank))
                        .put("score", abilityScore)
                        .put("observation_count", obsList.size)
                        .put("independent_count", independentObs.size)
                        .put("assisted_count", assistedObs.size)
                        .put("trailing_failures", trailingFails)
                        .put("has_period_activity", hasEvidenceInPeriod),
                )
            }

            val dimTotal = subs.length()
            val coverageRatio = if (dimTotal == 0) 0.0 else round2(dimTested.toDouble() / dimTotal)
            val dimScore: Any = if (dimTested == 0) {
                JSONObject.NULL
            } else {
                validAxesCount += 1
                round2(scoreSum / dimTested)
            }
            val dimLevel = if (dimTested == 0) "" else CompetencyFramework.rankToLevel((scoreSum / dimTested).roundToLong().toInt().coerceIn(0, 5))
            val dimStatus = when {
                dimTested == 0 -> "待测"
                subOut.objects().any { it.optString("status") == "待复验" } -> "待复验"
                subOut.objects().any { it.optString("status") == "有失误记录" } -> "有失误记录"
                else -> "已确认"
            }

            dimensionsOut.put(
                JSONObject()
                    .put("id", did)
                    .put("name", dim.optString("name"))
                    .put("weight", dim.optDouble("weight", 1.0))
                    .put("score", dimScore)
                    .put("level", dimLevel)
                    .put("status", dimStatus)
                    .put("tested_count", dimTested)
                    .put("total_count", dimTotal)
                    .put("coverage_ratio", coverageRatio)
                    .put("sub_abilities", subOut),
            )
        }

        val overallCoverage = if (totalAbilities == 0) 0.0 else round2(testedAbilities.toDouble() / totalAbilities)
        return JSONObject()
            .put("course_id", courseId)
            .put("framework_version", fw.optInt("version", 1))
            .put("start_day", startDay)
            .put("end_day", endDay)
            .put("as_of_ms", if (asOfMs == Long.MAX_VALUE) JSONObject.NULL else asOfMs)
            .put("chapter_id", chapterId)
            .put("dimensions", dimensionsOut)
            .put("tested_abilities", testedAbilities)
            .put("total_abilities", totalAbilities)
            .put("confirmed_abilities", confirmedAbilities)
            .put("coverage_ratio", overallCoverage)
            .put("valid_axes_count", validAxesCount)
            .put("use_list_fallback", validAxesCount < 3)
    }

    /** 只读归档旧课程进度到 legacy_archive；绝不伪造证据或能力等级。 */
    fun migrateLegacyRecords(comp: JSONObject, courseId: String, lessonProgress: JSONObject): Int {
        ensureComp(comp)
        if (courseId.isBlank()) return 0
        val archive = comp.getJSONObject("legacy_archive")
        var count = 0
        val keys = lessonProgress.keys()
        while (keys.hasNext()) {
            val k = keys.next()
            val v = lessonProgress.optJSONObject(k)
            val nested = v?.optJSONObject("lessons")
            if (nested != null) count += nested.length() else if (v != null) count += 1
        }
        archive.put(
            courseId,
            JSONObject()
                .put("course_id", courseId)
                .put("archived_at", LocalDateTime.now().withNano(0).toString())
                .put("read_only", true)
                .put("record_count", count)
                .put("raw_lesson_progress", cloneObj(lessonProgress)),
        )
        return count
    }
}
