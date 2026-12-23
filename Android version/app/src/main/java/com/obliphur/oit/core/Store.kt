package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDateTime
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

/** 数据文件读写: 写入先写 .tmp 再改名, 中途断电也不会留下半个文件. */
object Store {
    fun readObj(f: File): JSONObject? = try {
        if (f.exists()) JSONObject(f.readText(Charsets.UTF_8)) else null
    } catch (e: Exception) {
        null
    }

    /** 写盘次数: 同一个文件通过 Store.write 写一次就 +1, 只读快照缓存据此失效. */
    private val writes = ConcurrentHashMap<String, AtomicLong>()
    private val cacheLock = Any()
    private class Cached(val stamp: Long, val len: Long, val gen: Long, val obj: JSONObject?)
    private val cache = HashMap<String, Cached>()

    /**
     * 只读快照: 文件 (大小 / 修改时间) 和写盘代数都没变, 就不重新读盘 / 解析.
     * 给"只读不改"的地方用 (Compose 的 remember 里反复读同一份 course_state.json 之类);
     * 返回的对象是共享的, 调用方不要往里写.
     */
    fun readObjCached(f: File): JSONObject? {
        val key = f.absolutePath
        val gen = writes[key]?.get() ?: 0L
        val stamp = f.lastModified()
        val len = f.length()
        synchronized(cacheLock) {
            cache[key]?.let { c ->
                if (c.stamp == stamp && c.len == len && c.gen == gen) return c.obj
            }
            val o = readObj(f)
            cache[key] = Cached(stamp, len, gen, o)
            return o
        }
    }

    fun write(f: File, o: JSONObject): Boolean = try {
        f.parentFile?.mkdirs()
        val tmp = File(f.path + ".tmp")
        java.io.FileOutputStream(tmp).use { out ->        // 写完 fsync 再改名: 断电不会留下半个文件
            out.write(o.toString(1).toByteArray(Charsets.UTF_8))
            out.flush()
            runCatching { out.fd.sync() }
        }
        val ok = if (!tmp.renameTo(f)) {
            f.delete()
            tmp.renameTo(f)
        } else true
        if (ok) writes.computeIfAbsent(f.absolutePath) { AtomicLong() }.incrementAndGet()
        ok
    } catch (e: Exception) {
        false
    }

    /** 只追加的流水 (net_requests.log, settings_changes.log …). */
    fun append(f: File, text: String) {
        try {
            f.parentFile?.mkdirs()
            f.appendText("${LocalDateTime.now().format(Fmt.TS)}  $text\n", Charsets.UTF_8)
        } catch (_: Exception) {
        }
    }
}

fun JSONObject.dbl(key: String, def: Double = 0.0): Double {
    val v = opt(key) ?: return def
    return when (v) {
        is Number -> v.toDouble()
        is String -> v.toDoubleOrNull() ?: def
        else -> def
    }
}

fun JSONObject.strOrNull(key: String): String? =
    if (has(key) && !isNull(key)) optString(key) else null

fun JSONArray.objects(): List<JSONObject> =
    (0 until length()).mapNotNull { optJSONObject(it) }

fun JSONArray.strings(): List<String> =
    (0 until length()).mapNotNull { if (isNull(it)) null else opt(it)?.toString() }
