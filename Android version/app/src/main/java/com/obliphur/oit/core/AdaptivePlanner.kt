package com.obliphur.oit.core

import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.roundToInt

/** 只读规划，课程门禁与素养等级仍由原有逻辑决定。 */
internal object AdaptivePlanner {
    data class Progress(val done: Int, val total: Int, val started: Boolean = false)
    private data class Sample(val time: Long, val id: String, val passed: Boolean, val context: String)
    private val stage0 = setOf("music", "literature", "english")
    private val actions = mapOf("unseen" to "learn", "learning" to "resume", "pending" to "verify",
        "initial" to "verify", "weak" to "repair", "conflict" to "diagnose")
    private val defaultMinutes = mapOf("learn" to 15, "resume" to 10, "verify" to 6, "repair" to 12, "diagnose" to 10)
    private fun course(id: String) = if (id == "gk_english") "gaokao_english" else id

    private fun estimateMinutesAndYield(evidence: List<JSONObject>, cid: String): Pair<Int?, Map<String, Double>> {
        val rows = evidence.filter { course(it.optString("course_id")) == cid }
        if (rows.isEmpty()) return null to emptyMap()
        val vel = runCatching { LearningAnalytics.computeLearningVelocity(rows, "all") }.getOrNull() ?: return null to emptyMap()
        val avgMs = if (vel.isNull("avg_active_ms_to_master")) 0L else vel.optLong("avg_active_ms_to_master", 0L)
        val baseMin = if (avgMs > 0L) (avgMs / 60000.0).roundToInt().coerceIn(5, 45) else null
        val byCh = mutableMapOf<String, MutableSet<String>>()
        rows.forEach { r ->
            val m = r.optString("chapter_id")
            val a = r.optString("ability_id")
            if (m.isNotBlank() && a.isNotBlank()) byCh.getOrPut(m) { mutableSetOf() }.add(a)
        }
        val abDur = mutableMapOf<String, Double>()
        val items = vel.optJSONArray("items") ?: JSONArray()
        for (i in 0 until items.length()) {
            val it = items.optJSONObject(i) ?: continue
            val ms = it.optDouble("active_ms_to_master", 0.0)
            if (it.optBoolean("mastered") && ms > 0.0) abDur[it.optString("ability_id")] = ms
        }
        val yields = mutableMapOf<String, Double>()
        if (abDur.isNotEmpty()) {
            val ref = abDur.values.average()
            byCh.forEach { (mid, aids) ->
                val durs = aids.mapNotNull { abDur[it] }
                if (durs.isNotEmpty()) {
                    yields[mid] = (ref / durs.average().coerceAtLeast(1.0) * 0.5).coerceIn(0.1, 1.0)
                }
            }
        }
        return baseMin to yields
    }

    private fun samples(rows: List<JSONObject>, cid: String): Map<String, List<Sample>> {
        val rank = compareBy<JSONObject>({ it.optInt("rev", 1) }, { it.optLong("submitted_at") }, { it.optString("id") })
        val result = mutableMapOf<String, MutableList<Sample>>()
        val groups = rows.filter { course(it.optString("course_id")) == cid &&
            it.optString("chapter_id").isNotBlank() && it.optString("question_id").isNotBlank() }
            .groupBy { it.optString("chapter_id") to it.optString("question_id") }
        for ((key, group) in groups) {
            val (mid, qid) = key
            val parts = group.groupBy { it.optInt("part_index") }.values.map { it.maxWith(rank) }
            if (parts.size < parts.maxOf { it.optInt("part_count", 1) } || parts.any {
                    it.optBoolean("voided") || it.optBoolean("assisted") || it.optBoolean("converted_to_practice") ||
                        it.optInt("hint_count") != 0 || it.optString("effective_mode") !in setOf("test", "review") ||
                        it.opt("passed") !is Boolean
                }) continue
            val tag = parts.map { it.optString("context_tag").trim() }.distinct().singleOrNull().orEmpty()
            result.getOrPut(mid) { mutableListOf() }.add(Sample(parts.maxOf { it.optLong("submitted_at") },
                qid, parts.all { it.optBoolean("passed") }, if (qid in tag || tag == mid) "" else tag))
        }
        return result
    }

    private fun state(progress: Progress, samples: List<Sample>): JSONObject {
        val recent = samples.sortedWith(compareBy({ it.time }, { it.id })).takeLast(5)
        val n = recent.size
        val complete = progress.total > 0 && progress.done >= progress.total
        val name = when {
            n >= 2 && recent.takeLast(2).none { it.passed } -> "weak"
            n >= 3 && recent.takeLast(3).all { it.passed } ->
                if (recent.takeLast(3).map { it.context }.filter { it.isNotBlank() }.distinct().size >= 2) "transfer" else "stable"
            n > 0 && !recent.last().passed && recent.any { it.passed } -> "conflict"
            n > 0 -> if (recent.last().passed) "initial" else "pending"
            complete -> "pending"
            progress.done > 0 || progress.started -> "learning"
            else -> "unseen"
        }
        val confidence = when {
            n >= 3 && name in setOf("stable", "transfer", "weak") -> "high"
            n >= 2 -> "medium"
            else -> "low"
        }
        return JSONObject().put("state", name).put("confidence", confidence).put("samples", n).put("completed", complete)
            .put("verified", n >= 2 && recent.takeLast(2).all { it.passed })
    }

    fun plan(graph: KnowledgeGraph.Graph, progress: Map<String, Progress>, evidence: List<JSONObject>,
             goalId: String = "", yieldEstimates: Map<String, Double> = emptyMap()): JSONObject {
        val cid = course(graph.courseId)
        val samples = samples(evidence, cid)
        val states = JSONObject()
        val done = mutableSetOf<String>()
        val weak = mutableSetOf<String>()
        for (mid in graph.nodes.keys) {
            val row = state(progress[mid] ?: Progress(0, 0), samples[mid].orEmpty())
            states.put(mid, row)
            val name = row.getString("state")
            if (row.getBoolean("verified") ||
                (cid in stage0 && row.getBoolean("completed") && row.getInt("samples") == 0)) done.add(mid)
            if (name in setOf("weak", "conflict")) weak.add(mid)
        }
        val result = KnowledgeGraph.recommendPlan(graph, done, weak, goalId).put("states", states).put("action", "")
        if (result.has("error")) return result
        val pending = result.getJSONArray("ordered_path").objects().map { it.getString("id") }.toSet()
        val upstreamOfGoal = if (goalId.isNotEmpty() && goalId in graph.nodes) KnowledgeGraph.upstream(graph, goalId).toSet() else emptySet()
        val (autoMin, autoYields) = if (yieldEstimates.isEmpty()) estimateMinutesAndYield(evidence, cid) else null to emptyMap()
        val effYields = if (yieldEstimates.isNotEmpty()) yieldEstimates else autoYields
        val ready = result.getJSONArray("unlocked").objects()
        for (row in ready) {
            val mid = row.getString("id")
            val s = states.getJSONObject(mid)
            val relevance = when {
                goalId.isEmpty() -> 0.5
                mid == goalId -> 1.0
                goalId in graph.nodes.getValue(mid).dependents -> 0.8
                mid in upstreamOfGoal -> 0.65
                else -> 0.3
            }
            val blocking = KnowledgeGraph.downstream(graph, mid).count { it in pending }.toDouble() / maxOf(1, pending.size - 1)
            val name = s.getString("state")
            val weakness = when (name) { "weak" -> 1.0; "conflict" -> 0.8; "learning" -> 0.4; else -> 0.0 }
            val benefit = (effYields[mid] ?: 0.5).coerceIn(0.0, 1.0)
            val uncertainty = when (s.getString("confidence")) { "low" -> 1.0; "medium" -> 0.5; else -> 0.0 }
            val score = 30 * relevance + 25 * blocking + 20 * weakness + 15 * benefit + 10 * uncertainty
            val act = actions.getValue(name)
            row.put("priority", (score * 100).roundToInt() / 100.0).put("action", act)
                .put("estimated_minutes", autoMin ?: defaultMinutes[act] ?: 10)
        }
        val ranked = ready.sortedByDescending { it.getDouble("priority") }
        result.put("unlocked", JSONArray(ranked))
        ranked.firstOrNull()?.let {
            val act = it.getString("action")
            result.put("recommended_next", it.getString("id")).put("action", act)
                .put("estimated_minutes", it.optInt("estimated_minutes", defaultMinutes[act] ?: 10))
        }
        return result
    }

    fun coursePlan(courseId: String, store: CourseProgressStore, goalId: String = ""): JSONObject {
        val cid = course(courseId)
        val items = mutableListOf<JSONObject>()
        val progress = if (cid in stage0) {
            val units = JSONObject(ToolProtocol.resource("course_stage0.json")).getJSONObject(cid).getJSONObject("units")
            val attempts = store.stage0Attempts(cid)
            units.keys().asSequence().associateWith { mid ->
                val unit = units.getJSONObject(mid)
                items.add(unit.put("id", mid))
                val tasks = unit.getJSONArray("independent_tasks").objects()
                val count = tasks.count { task ->
                    val r = attempts.optJSONObject(task.getString("id")) ?: return@count false
                    r.optString("task_kind").ifBlank { "independent" } == "independent" &&
                        (r.optString("submitted_at").isNotBlank() || r.optString("updated_at").isNotBlank())
                }
                Progress(count, tasks.size)
            }
        } else {
            val topics = CourseCatalog.curriculum(cid)?.topics.orEmpty()
            for (topic in topics) items.add(JSONObject().put("id", topic.id).put("name", topic.title)
                .put("prerequisites", JSONArray(topic.prerequisites)))
            store.planningProgress(cid, topics)
        }
        val evidence = store.competency().getJSONObject("evidence")
        return plan(KnowledgeGraph.build(courseId, items), progress,
            evidence.keys().asSequence().mapNotNull { evidence.optJSONObject(it) }.toList(), goalId)
    }
}
