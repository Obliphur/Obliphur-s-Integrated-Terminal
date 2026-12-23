package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** 只同步当前题；本机完整练习队列和检验记录仍各自保存。 */
internal data class CourseResume(
    val ts: Long, val kind: String = "", val module: String = "", val lesson: String = "",
    val id: String = "", val stem: String = "", val draft: String = "", val number: Int = 1,
    val draftImages: List<JSONObject> = emptyList(),
    val questionImageRefs: List<JSONObject> = emptyList(),
) {
    fun json() = JSONObject().put("ts", ts).apply {
        if (kind.isNotEmpty()) put("kind", kind).put("module_id", module).put("lesson_id", lesson)
            .put("id", id).put("stem", stem).put("draft", draft).put("number", number)
        val cleanImages = sanitizeDraftImages(draftImages)
        if (cleanImages.isNotEmpty()) {
            val arr = JSONArray()
            cleanImages.forEach { arr.put(it) }
            put("draft_images", arr)
        }
        val cleanQImgs = sanitizeQuestionImageRefs(questionImageRefs)
        if (cleanQImgs.isNotEmpty()) {
            val arr = JSONArray()
            cleanQImgs.forEach { arr.put(it) }
            put("question_image_refs", arr)
        }
    }

    fun matches(item: GaokaoLesson) = kind == "check" && module == item.moduleId && lesson == item.id &&
        id == item.mastery.optLong("rev").toString() && stem == item.mastery.optJSONObject("active")?.optString("stem")

    companion object {
        /** 仅保留轻量图片引用（sha256/mime/size/width/height/enhance/rotation），剔除任何 data: base64。 */
        fun sanitizeDraftImages(raw: List<JSONObject>): List<JSONObject> {
            val out = mutableListOf<JSONObject>()
            val seen = linkedSetOf<String>()
            for (item in raw) {
                val sha = item.optString("sha256").trim().lowercase()
                if (sha.isEmpty() || sha.startsWith("data:", ignoreCase = true) || !seen.add(sha)) continue
                val clean = JSONObject().put("sha256", sha.take(128))
                val mime = item.optString("mime").trim().lowercase()
                if (mime.isNotEmpty() && !mime.startsWith("data:")) clean.put("mime", mime.take(64))
                if (item.has("size") && item.optLong("size", 0L) > 0L) clean.put("size", item.optLong("size"))
                if (item.has("width") && item.optInt("width", 0) > 0) clean.put("width", item.optInt("width"))
                if (item.has("height") && item.optInt("height", 0) > 0) clean.put("height", item.optInt("height"))
                val enhance = item.optString("enhance").trim()
                if (enhance.isNotEmpty() && enhance in listOf("orig", "deshadow", "bw_high_contrast")) {
                    clean.put("enhance", enhance)
                }
                val rot = item.optInt("rotation", 0)
                if (rot != 0) clean.put("rotation", ((rot % 4) + 4) % 4)
                out.add(clean)
                if (out.size >= 24) break
            }
            return out
        }

        private fun parseDraftImages(arr: JSONArray?): List<JSONObject> {
            if (arr == null) return emptyList()
            val raw = mutableListOf<JSONObject>()
            for (i in 0 until arr.length()) {
                when (val entry = arr.opt(i)) {
                    is JSONObject -> raw.add(entry)
                    is String -> {
                        val s = entry.trim()
                        if (s.isNotEmpty() && !s.startsWith("data:", ignoreCase = true)) {
                            raw.add(JSONObject().put("sha256", s))
                        }
                    }
                }
            }
            return sanitizeDraftImages(raw)
        }

        /** 只保留轻量题目配图引用；恢复断点时据此重新加载题目原图。 */
        fun sanitizeQuestionImageRefs(raw: List<JSONObject>): List<JSONObject> {
            val out = mutableListOf<JSONObject>()
            val seen = linkedSetOf<String>()
            for (item in raw) {
                val sha = item.optString("sha256").ifBlank { item.optString("id") }.trim().lowercase()
                if (sha.isEmpty() || sha.startsWith("data:", ignoreCase = true) || !seen.add(sha)) continue
                val clean = JSONObject().put("sha256", sha).put("id", sha)
                val role = item.optString("role").trim()
                clean.put("role", role.takeIf { it.isNotEmpty() && !it.startsWith("data:", ignoreCase = true) }?.take(40) ?: "question")
                val mime = item.optString("mime").trim().lowercase()
                if (mime.startsWith("image/") && !mime.contains("base64")) clean.put("mime", mime.take(64))
                val caption = item.optString("caption").trim()
                if (caption.isNotEmpty() && !caption.startsWith("data:", ignoreCase = true)) clean.put("caption", caption.take(120))
                val prompt = item.optString("prompt").trim()
                if (prompt.isNotEmpty() && !prompt.startsWith("data:", ignoreCase = true)) clean.put("prompt", prompt.take(240))
                for (k in listOf("width", "height")) {
                    val v = item.optInt(k, 0)
                    if (v > 0 && v <= 65535) clean.put(k, v)
                }
                out.add(clean)
                if (out.size >= 2) break
            }
            return out
        }

        private fun parseQuestionImageRefs(arr: JSONArray?): List<JSONObject> {
            if (arr == null) return emptyList()
            val raw = mutableListOf<JSONObject>()
            for (i in 0 until arr.length()) {
                when (val entry = arr.opt(i)) {
                    is JSONObject -> raw.add(entry)
                    is String -> {
                        val s = entry.trim()
                        if (s.isNotEmpty() && !s.startsWith("data:", ignoreCase = true)) {
                            raw.add(JSONObject().put("sha256", s))
                        }
                    }
                }
            }
            return sanitizeQuestionImageRefs(raw)
        }

        fun parse(course: String, obj: JSONObject?): CourseResume? {
            if (obj == null) return null
            val stamp = obj.opt("ts")
            if (stamp !is Int && stamp !is Long) return null
            val ts = obj.optLong("ts")
            if (ts !in 1L until (1L shl 53)) return null
            if (obj.length() == 1) return CourseResume(ts)
            val kind = obj.optString("kind")
            val module = obj.optString("module_id")
            val lesson = obj.optString("lesson_id")
            val id = obj.optString("id")
            val stem = obj.opt("stem") as? String ?: return null
            val number = obj.optInt("number", 1).coerceIn(1, 10000)
            if (kind !in listOf("practice", "check") || kind == "check" && lesson.isBlank() ||
                id.isBlank() || stem.isBlank() ||
                CourseCatalog.curriculum(course)?.topics?.none { it.id == module } != false) return null
            val draftImages = parseDraftImages(obj.optJSONArray("draft_images"))
            val questionImageRefs = parseQuestionImageRefs(obj.optJSONArray("question_image_refs"))
            return CourseResume(ts, kind, module, lesson.take(256), id.take(256), stem.take(18000),
                obj.optString("draft").take(12000), number, draftImages, questionImageRefs)
        }
    }
}

/** 单独的小文件避免输入草稿时反复重写整份课表。所有实例共用锁，清除也保留时间戳。 */
internal class CourseResumeStore(dir: File, private val course: String) {
    private val file = File(dir, "course/android_practice/${course}_resume.json")
    fun read() = synchronized(lock) { CourseResume.parse(course, Store.readObj(file)) }
    fun modified() = file.lastModified()

    fun merge(obj: JSONObject?): Boolean = synchronized(lock) {
        val remote = CourseResume.parse(course, obj) ?: return false
        remote.ts > (read()?.ts ?: 0L) && Store.write(file, remote.json())
    }

    fun update(change: (CourseResume?) -> CourseResume?): Boolean = synchronized(lock) {
        val old = read()
        val next = change(old) ?: return true
        val ts = maxOf(System.currentTimeMillis(), (old?.ts ?: 0L) + 1)
        Store.write(file, next.copy(ts = ts).json())
    }

    fun check(item: GaokaoLesson, draft: String? = null, draftImages: List<JSONObject>? = null): Boolean = update { old ->
        val active = item.mastery.optJSONObject("active")
        val same = old?.kind == "check" && old.module == item.moduleId && old.lesson == item.id
        if (active == null) CourseResume(0).takeIf { same }
        else {
            val stem = active.optString("stem")
            val previous = old?.takeIf { same && it.stem == stem }
            CourseResume(0, "check", item.moduleId, item.id, item.mastery.optLong("rev").toString(), stem,
                draft ?: previous?.draft.orEmpty(), previous?.number ?: 1,
                draftImages ?: previous?.draftImages.orEmpty())
        }
    }

    companion object { private val lock = Any() }
}
