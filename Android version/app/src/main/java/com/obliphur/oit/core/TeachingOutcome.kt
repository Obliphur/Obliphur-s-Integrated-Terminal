package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject

/** 仅登记已执行的教学。会话保存过程，报告按当前证据重算归因。 */
object TeachingOutcome {
    fun recordEpisode(
        session: JSONObject, episodeId: String, strategyId: String, chapterId: String,
        abilityIds: List<String>, questionIds: List<String>, completedAt: Long,
        selectionReason: String = "default", strategyVersion: Int = 1,
        priorMastery: String = "", personaId: String = "", durationMs: Long = 0, hintCount: Int = 0,
        knowledgeType: String = "", stage: String = "", allowEmptyQuestions: Boolean = false,
    ): Boolean {
        val abilities = abilityIds.map { it.trim() }.filter { it.isNotEmpty() }.toSortedSet()
        val questions = questionIds.map { it.trim() }.filter { it.isNotEmpty() }.toSortedSet()
        val normStrat = LearningAnalytics.normalizeStrategyId(strategyId)
        if (session.optString("id").isBlank() || session.optString("course_id").isBlank() ||
            episodeId.isBlank() || chapterId.isBlank() || abilities.isEmpty() ||
            (questions.isEmpty() && !allowEmptyQuestions) ||
            completedAt <= 0 || strategyVersion < 1 || normStrat !in LearningAnalytics.strategyLabels) return false
        val episodes = session.optJSONObject("teaching_episodes") ?: JSONObject()
        if (episodes.has(episodeId)) return false
        val ep = JSONObject().put("episode_id", episodeId)
            .put("course_id", session.getString("course_id")).put("chapter_id", chapterId)
            .put("strategy_id", normStrat).put("strategy_version", strategyVersion)
            .put("ability_ids", JSONArray(abilities)).put("question_ids", JSONArray(questions))
            .put("completed_at", completedAt).put("selection_reason", selectionReason)
            .put("prior_mastery", priorMastery).put("persona_id", personaId)
            .put("duration_ms", durationMs.coerceAtLeast(0)).put("hint_count", hintCount.coerceAtLeast(0))
        if (knowledgeType.isNotBlank()) ep.put("knowledge_type", knowledgeType.trim().take(48))
        if (stage.isNotBlank()) ep.put("stage", stage.trim().take(32))
        episodes.put(episodeId, ep)
        session.put("teaching_episodes", episodes).put("updated_at", maxOf(session.optLong("updated_at"), completedAt))
        return true
    }

    /** 将后续独立检验题关联至唯一无歧义的近期已完成教学过程；存在多个候选时不强行归因。 */
    fun linkEpisodeQuestion(
        session: JSONObject, chapterId: String, abilityIds: List<String>,
        questionId: String, nowMs: Long, maxWindowMs: Long = 7L * 86_400_000L,
    ): String {
        val qid = questionId.trim()
        val ch = chapterId.trim()
        val abSet = abilityIds.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        val episodes = session.optJSONObject("teaching_episodes") ?: return ""
        if (qid.isEmpty() || ch.isEmpty() || abSet.isEmpty()) return ""
        val keys = episodes.keys().asSequence().toList()
        if (keys.any { episodes.optJSONObject(it)?.optJSONArray("question_ids").hasId(qid) }) return ""
        val cid = session.optString("course_id")
        val candidates = keys.mapNotNull { episodes.optJSONObject(it) }.filter { ep ->
            val end = ep.optLong("completed_at", 0L)
            end in 1L..nowMs && nowMs - end <= maxWindowMs &&
                ep.optString("course_id") == cid && ep.optString("chapter_id") == ch &&
                ep.optJSONArray("ability_ids")?.let { arr -> (0 until arr.length()).any { arr.optString(it) in abSet } } == true
        }
        val target = candidates.singleOrNull() ?: return ""
        val qArr = target.optJSONArray("question_ids") ?: JSONArray()
        val merged = ((0 until qArr.length()).map { qArr.optString(it) } + qid)
            .map { it.trim() }.filter { it.isNotEmpty() }.toSortedSet()
        target.put("question_ids", JSONArray(merged))
        session.put("updated_at", maxOf(session.optLong("updated_at"), nowMs))
        return target.optString("episode_id")
    }

    private fun JSONArray?.hasId(id: String): Boolean =
        this != null && id.isNotBlank() && (0 until length()).any { optString(it) == id }

    fun strategySamples(rows: List<JSONObject>, sessions: JSONObject): List<JSONObject> {
        val samples = mutableListOf<JSONObject>()
        val groups = mutableMapOf<Pair<String, String>, MutableMap<Int, JSONObject>>()
        for (row in rows) {
            val sid = row.optString("session_id")
            val qid = row.optString("question_id")
            val session = sessions.optJSONObject(sid)
            val episodes = session?.optJSONObject("teaching_episodes")
            val candidates = episodes?.keys()?.asSequence()?.mapNotNull { episodes.optJSONObject(it) }
                ?.filter { it.optJSONArray("question_ids").hasId(qid) }?.toList().orEmpty()
            if (candidates.isEmpty()) {
                if (row.optString("teaching_strategy").isNotBlank()) samples.add(row)
                continue
            }
            val ep = candidates.singleOrNull() ?: continue
            if (session == null || sid.isBlank() || row.optBoolean("voided") || row.optBoolean("assisted") ||
                row.optBoolean("converted_to_practice") || row.optInt("hint_count") != 0 ||
                row.optString("effective_mode") !in setOf("test", "review") ||
                session.optJSONArray("converted_question_ids").hasId(qid)) continue
            val cur = session.optJSONObject("current_question")
            if (cur != null && cur.optString("question_id").ifBlank { cur.optString("id") } == qid &&
                (cur.optBoolean("converted_to_practice") || cur.optBoolean("assisted") ||
                    cur.optString("effective_mode") == "practice")) continue
            val cid = row.optString("course_id")
            val chapter = row.optString("chapter_id")
            val epStrat = LearningAnalytics.normalizeStrategyId(ep.optString("strategy_id"))
            if (ep.optLong("completed_at") !in 1L..row.optLong("submitted_at") ||
                ep.optString("episode_id").isBlank() || epStrat !in LearningAnalytics.strategyLabels ||
                cid.isBlank() || cid != session.optString("course_id") || cid != ep.optString("course_id") ||
                chapter.isBlank() || chapter != ep.optString("chapter_id") ||
                !ep.optJSONArray("ability_ids").hasId(row.optString("ability_id"))) continue
            val parts = groups.getOrPut(sid to qid) { mutableMapOf() }
            parts[row.optInt("part_index")] = JSONObject(row.toString())
                .put("episode_id", ep.getString("episode_id")).put("teaching_strategy", epStrat)
        }
        for (parts in groups.values) {
            samples.add(parts.values.first()
                .put("strategy_score", parts.values.count { it.optBoolean("passed") }.toDouble() / parts.size)
                .put("outcome_ids", JSONArray(parts.values.map { it.optString("id") }.sorted())))
        }
        return samples
    }
}
