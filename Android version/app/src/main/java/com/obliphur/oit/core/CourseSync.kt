package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.UUID

/** 对应桌面 course_sync.py，重置、笔记和每条复习资料各自合并。 */
internal object CourseSync {
    fun stamp(row: JSONObject, key: String = "sync_rev") {
        val previous = row.optString(key).substringBefore('-').takeIf { it.length <= 13 }?.toLongOrNull() ?: 0L
        val tick = maxOf(System.currentTimeMillis(), previous + 1)
        row.put(key, tick.toString().padStart(13, '0') + "-" + UUID.randomUUID().toString().replace("-", ""))
    }

    fun mergeLesson(local: JSONObject, remote: JSONObject, rank: Map<String, Int>): Boolean {
        val reset = remote.optString("reset_rev")
        val previous = local.optString("reset_rev")
        val status = remote.optString("status", "todo")
        var changed = false
        if (status in rank && (reset > previous || reset == previous &&
                rank.getValue(status) > (rank[local.optString("status")] ?: 0))) {
            local.put("status", status).put("reset_rev", reset)
            for (key in listOf("completed_at", "passed_by")) local.put(key, if (status == "done") remote.optString(key) else "")
            changed = true
        }
        if (remote.optInt("review_count") > local.optInt("review_count")) {
            local.put("review_count", remote.optInt("review_count"))
            changed = true
        }
        val newer = remote.optString("updated_at") > local.optString("updated_at")
        val rev = remote.optString("note_rev")
        val prior = local.optString("note_rev")
        val note = remote.optString("note").take(2000)
        if (rev > prior || rev.isEmpty() && prior.isEmpty() && note.isNotBlank() && (newer || local.optString("note").isBlank())) {
            local.put("note", note).put("note_rev", rev)
            changed = true
        }
        if (newer) local.put("updated_at", remote.optString("updated_at"))
        return changed || newer
    }

    private val limits = mapOf("triggers" to 120, "expression_bank" to 80,
        "weak:music" to 60, "weak:literature" to 60, "weak:english" to 60)

    private fun rows(root: JSONObject, name: String): List<JSONObject> {
        val owner = if (name == "triggers") root else root.optJSONObject("courses")
            ?.optJSONObject(name.substringAfter(':', "english"))
        return owner?.optJSONArray(if (name.startsWith("weak:")) "weak_items" else name)?.objects().orEmpty()
    }

    private fun save(root: JSONObject, name: String, rows: List<JSONObject>) {
        val owner = if (name == "triggers") root else {
            val courses = root.optJSONObject("courses") ?: JSONObject().also { root.put("courses", it) }
            val cid = name.substringAfter(':', "english")
            courses.optJSONObject(cid) ?: JSONObject().also { courses.put(cid, it) }
        }
        owner.put(if (name.startsWith("weak:")) "weak_items" else name, JSONArray(rows))
    }

    fun export(root: JSONObject): JSONObject = JSONObject().apply {
        for (name in limits.keys) {
            val list = rows(root, name)
            if (list.isNotEmpty()) put(name, JSONArray(list))
        }
        root.optJSONArray("learning_removed")?.let { put("removed", it) }
    }

    private val order = compareBy<JSONObject>({ it.optString("sync_rev") },
        { it.optString("updated_at", it.optString("last_ts", it.optString("created_at"))) }, { it.optString("id") })

    fun merge(root: JSONObject, doc: JSONObject): Boolean {
        val previous = root.optJSONArray("learning_removed")?.strings().orEmpty()
        val removed = (previous + doc.optJSONArray("removed")?.strings().orEmpty()).filter { it.length in 1..80 }.toSortedSet()
        var changed = previous != removed.toList()
        if (changed) root.put("learning_removed", JSONArray(removed))
        for ((name, limit) in limits) {
            val old = rows(root, name)
            val combined = (old + doc.optJSONArray(name)?.objects().orEmpty())
                .filter { it.optString("id").length in 1..80 && it.optString("id") !in removed }
                .groupBy { it.optString("id") }.values.map { it.maxWith(order) }
            val result = if (name.startsWith("weak:")) {
                combined.sortedWith(compareBy<JSONObject> { it.optInt("wrong_count") }.then(order)).takeLast(limit)
            } else {
                val field = if (name == "triggers") "created_at" else "added_at"
                combined.sortedWith(compareBy<JSONObject> { it.optString(field) }.then(order).reversed()).take(limit)
            }
            if (result != old) {
                save(root, name, result)
                changed = true
            }
        }
        return changed
    }

    fun materials(root: JSONObject, course: String): List<JSONObject> = buildList {
        if (course == "english") addAll(rows(root, "expression_bank"))
        addAll(rows(root, "weak:$course"))
        addAll(rows(root, "triggers").filter { it.optString("course") == course })
    }

    /** 与桌面间隔复习一致，连续三次命中后将薄弱项移出列表。 */
    fun review(root: JSONObject, course: String, id: String, rev: String, hit: Boolean, day: LocalDate): Boolean {
        val entry = materials(root, course).firstOrNull { it.optString("id") == id } ?: return false
        if (entry.optString("sync_rev") != rev || entry.optString("next_review_day") > day.toString()) return false
        val level = entry.optInt("srs_level")
        val now = LocalDateTime.now().withNano(0).toString()
        val days = when {
            entry.has("phrase") -> {
                val count = entry.optInt("review_count")
                val index = if (!hit || count == 0) 0 else level.coerceIn(0, 4)
                entry.put("review_count", count + 1).put("srs_level", if (hit) minOf(4, index + 1) else 0)
                    .put("updated_at", now)
                listOf(1, 3, 7, 14, 30)[index]
            }
            entry.has("prompt") -> {
                val streak = if (hit) entry.optInt("correct_streak") + 1 else 0
                if (streak >= 3) {
                    val name = "weak:$course"
                    save(root, name, rows(root, name).filterNot { it.optString("id") == id })
                    val removed = root.optJSONArray("learning_removed")?.strings().orEmpty() + id
                    root.put("learning_removed", JSONArray(removed.toSortedSet()))
                    return true
                }
                val next = if (hit) (level + 1).coerceIn(1, 3) else 0
                entry.put("correct_streak", streak).put("srs_level", next).put("last_ts", now)
                if (!hit) entry.put("wrong_count", entry.optInt("wrong_count", 1) + 1)
                listOf(0, 1, 3, 7)[next]
            }
            else -> return false
        }
        entry.put("next_review_day", day.plusDays(days.toLong()).toString())
        stamp(entry)
        return true
    }

    /** 与桌面 course_sync.touch_setting_mt 一致：为高考设置项写入单调递增毫秒时间戳。 */
    fun touchSettingMt(owner: JSONObject, key: String, tsMs: Long = System.currentTimeMillis()): Long {
        val mts = owner.optJSONObject("settings_mt") ?: JSONObject().also { owner.put("settings_mt", it) }
        val old = mts.optLong(key, 0L)
        val tick = maxOf(tsMs, old + 1L)
        mts.put(key, tick)
        return tick
    }

    private fun wrongTs(row: JSONObject): String =
        row.optString("updated_at").ifBlank {
            row.optString("last_reviewed_at").ifBlank { row.optString("last_wrong_at") }
        }

    /** 与桌面 course_sync.merge_wrong_book 一致：按 id/exercise_id 合并高考错题本。 */
    fun mergeWrongBook(localList: JSONArray?, remoteList: JSONArray?, limit: Int = 120): Pair<JSONArray, Boolean> {
        if (remoteList == null) return (localList ?: JSONArray()) to false
        val byId = linkedMapOf<String, JSONObject>()
        val order = mutableListOf<String>()
        if (localList != null) {
            for (i in 0 until localList.length()) {
                val raw = localList.optJSONObject(i) ?: continue
                val eid = raw.optString("id").ifBlank { raw.optString("exercise_id") }.trim()
                if (eid.isEmpty()) continue
                val copy = JSONObject(raw.toString()).put("id", eid).put("exercise_id", eid)
                byId[eid] = copy
                order.add(eid)
            }
        }
        var changed = false
        for (i in 0 until remoteList.length()) {
            val raw = remoteList.optJSONObject(i) ?: continue
            val eid = raw.optString("id").ifBlank { raw.optString("exercise_id") }.trim()
            if (eid.isEmpty()) continue
            val rem = JSONObject(raw.toString()).put("id", eid).put("exercise_id", eid)
            val loc = byId[eid]
            if (loc == null) {
                byId[eid] = rem
                order.add(eid)
                changed = true
                continue
            }
            val lTs = wrongTs(loc)
            val rTs = wrongTs(rem)
            val lWc = loc.optInt("wrong_count", 1)
            val rWc = rem.optInt("wrong_count", 1)
            if (rTs > lTs) {
                val merged = JSONObject(rem.toString()).put("wrong_count", maxOf(lWc, rWc))
                for (k in listOf("stem", "expected_answer", "solution", "diagram_svg", "module_id")) {
                    if (merged.optString(k).isBlank() && loc.optString(k).isNotBlank()) merged.put(k, loc.optString(k))
                }
                if (merged.toString() != loc.toString()) {
                    byId[eid] = merged
                    changed = true
                }
            } else {
                var rowChanged = false
                if (rWc > lWc) { loc.put("wrong_count", rWc); rowChanged = true }
                if (rTs == lTs && rem.optBoolean("mastered") && !loc.optBoolean("mastered")) {
                    loc.put("mastered", true)
                    loc.put("srs_level", maxOf(loc.optInt("srs_level", 0), rem.optInt("srs_level", 0)))
                    rowChanged = true
                }
                if (rowChanged) changed = true
            }
        }
        val sorted = order.mapNotNull { byId[it] }.sortedBy { wrongTs(it) }
        val trimmed = if (sorted.size > limit) sorted.takeLast(limit) else sorted
        val out = JSONArray()
        trimmed.forEach { out.put(it) }
        return out to changed
    }
}
