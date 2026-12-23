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

    /** 按 sha256 保序合并图片引用数组，防止旧版本覆盖丢图，同时剔除任何 data: base64。 */
    private fun mergeImageRefs(localRefs: JSONArray?, remoteRefs: JSONArray?): JSONArray {
        val out = JSONArray()
        val seen = linkedSetOf<String>()
        for (src in listOf(localRefs, remoteRefs)) {
            if (src == null) continue
            for (i in 0 until src.length()) {
                val ref = when (val entry = src.opt(i)) {
                    is JSONObject -> entry
                    is String -> entry.trim()
                        .takeIf { it.isNotEmpty() && !it.startsWith("data:", ignoreCase = true) }
                        ?.let { JSONObject().put("sha256", it) }
                    else -> null
                } ?: continue
                val sha = ref.optString("sha256").ifBlank { ref.optString("id") }
                    .ifBlank { ref.optString("hash") }.trim().lowercase()
                if (sha.isEmpty() || !seen.add(sha)) continue
                val copy = JSONObject(ref.toString()).put("sha256", sha)
                // 防御性剔除可能混入的 data URL 或内联 base64
                for (k in listOf("data", "data_url", "b64", "image_b64")) {
                    if (copy.has(k)) copy.remove(k)
                }
                val url = copy.optString("url")
                if (url.startsWith("data:", ignoreCase = true)) copy.remove("url")
                out.put(copy)
            }
        }
        return out
    }

    /** 合并字符串数组（保序去重）。 */
    private fun mergeStringArray(primary: JSONArray?, secondary: JSONArray?, limit: Int = 24): JSONArray {
        val out = JSONArray()
        val seen = linkedSetOf<String>()
        for (src in listOf(primary, secondary)) {
            if (src == null) continue
            for (i in 0 until src.length()) {
                val s = src.optString(i).trim()
                if (s.isNotEmpty() && seen.add(s)) {
                    out.put(s)
                    if (out.length() >= limit) return out
                }
            }
        }
        return out
    }

    /** 判断 JSON 字段是否有实质内容。 */
    private fun hasValue(obj: JSONObject, key: String): Boolean {
        if (!obj.has(key) || obj.isNull(key)) return false
        return when (val v = obj.opt(key)) {
            is String -> v.isNotBlank()
            is JSONArray -> v.length() > 0
            is JSONObject -> v.length() > 0
            else -> true
        }
    }

    /** 与桌面 course_sync.merge_wrong_book 一致：按 id/exercise_id 合并高考错题本并保留图片引用。 */
    fun mergeWrongBook(localList: JSONArray?, remoteList: JSONArray?, limit: Int = 240): Pair<JSONArray, Boolean> {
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
        val refKeys = listOf("user_image_refs", "first_image_refs", "question_image_refs")
        val keepKeys = listOf(
            "stem", "expected_answer", "solution", "diagram_svg", "module_id",
            "origin_img_ref", "corrected_img_ref", "submission_mode", "recognized_answer",
            "annotation_overlay", "first_error_summary", "sub_tags", "image_hashes",
            "image_count", "transcription",
        )
        val backfillLocalKeys = listOf(
            "origin_img_ref", "corrected_img_ref", "submission_mode", "recognized_answer",
            "annotation_overlay", "first_error_summary", "sub_tags", "image_hashes",
        )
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
                for (k in keepKeys) {
                    if (!hasValue(merged, k) && hasValue(loc, k)) merged.put(k, loc.opt(k))
                }
                for (rk in refKeys) {
                    val comb = mergeImageRefs(loc.optJSONArray(rk), merged.optJSONArray(rk))
                    if (comb.length() > 0) merged.put(rk, comb)
                }
                val mergedHashes = mergeStringArray(merged.optJSONArray("image_hashes"), loc.optJSONArray("image_hashes"), limit = 64)
                if (mergedHashes.length() > 0) merged.put("image_hashes", mergedHashes)
                val mergedTags = mergeStringArray(merged.optJSONArray("sub_tags"), loc.optJSONArray("sub_tags"), limit = 16)
                if (mergedTags.length() > 0) merged.put("sub_tags", mergedTags)
                if (loc.optBoolean("correction_verified") && !merged.optBoolean("correction_verified")) {
                    merged.put("correction_verified", true)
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
                for (rk in refKeys) {
                    val prev = loc.optJSONArray(rk)
                    val comb = mergeImageRefs(prev, rem.optJSONArray(rk))
                    if (comb.length() > 0 && comb.toString() != (prev?.toString() ?: "[]")) {
                        loc.put(rk, comb)
                        rowChanged = true
                    }
                }
                for (k in backfillLocalKeys) {
                    if (!hasValue(loc, k) && hasValue(rem, k)) {
                        loc.put(k, rem.opt(k))
                        rowChanged = true
                    }
                }
                val prevHashes = loc.optJSONArray("image_hashes")
                val mergedHashes = mergeStringArray(prevHashes, rem.optJSONArray("image_hashes"), limit = 64)
                if (mergedHashes.length() > 0 && mergedHashes.toString() != (prevHashes?.toString() ?: "[]")) {
                    loc.put("image_hashes", mergedHashes)
                    rowChanged = true
                }
                val prevTags = loc.optJSONArray("sub_tags")
                val mergedTags = mergeStringArray(prevTags, rem.optJSONArray("sub_tags"), limit = 16)
                if (mergedTags.length() > 0 && mergedTags.toString() != (prevTags?.toString() ?: "[]")) {
                    loc.put("sub_tags", mergedTags)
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
