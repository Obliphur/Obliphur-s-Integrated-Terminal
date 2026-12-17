package com.obliphur.oit.core

import org.json.JSONObject
import java.io.File

/** 只同步当前题；本机完整练习队列和检验记录仍各自保存。 */
internal data class CourseResume(
    val ts: Long, val kind: String = "", val module: String = "", val lesson: String = "",
    val id: String = "", val stem: String = "", val draft: String = "", val number: Int = 1,
) {
    fun json() = JSONObject().put("ts", ts).apply {
        if (kind.isNotEmpty()) put("kind", kind).put("module_id", module).put("lesson_id", lesson)
            .put("id", id).put("stem", stem).put("draft", draft).put("number", number)
    }

    fun matches(item: GaokaoLesson) = kind == "check" && module == item.moduleId && lesson == item.id &&
        id == item.mastery.optLong("rev").toString() && stem == item.mastery.optJSONObject("active")?.optString("stem")

    companion object {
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
            return CourseResume(ts, kind, module, lesson.take(256), id.take(256), stem.take(18000),
                obj.optString("draft").take(12000), number)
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

    fun check(item: GaokaoLesson, draft: String? = null): Boolean = update { old ->
        val active = item.mastery.optJSONObject("active")
        val same = old?.kind == "check" && old.module == item.moduleId && old.lesson == item.id
        if (active == null) CourseResume(0).takeIf { same }
        else {
            val stem = active.optString("stem")
            val previous = old?.takeIf { same && it.stem == stem }
            CourseResume(0, "check", item.moduleId, item.id, item.mastery.optLong("rev").toString(), stem,
                draft ?: previous?.draft.orEmpty(), previous?.number ?: 1)
        }
    }

    companion object { private val lock = Any() }
}
