package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDateTime
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

/** 数据文件读写: 写入先写 .tmp 再改名, 中途断电也不会留下半个文件. */
object Store {
    /**
     * 异步写盘: OitApp 启动时打开. Store.write 只在调用线程上序列化 JSON, 写文件 + fsync 由
     * 一条专属的写盘线程完成; 同一个文件的多次写入合并成最后一次 (整份快照, 后写覆盖先写).
     * 读的时候会先看还没落盘的快照, 所以"刚写完就读"仍然读得到最新内容.
     * 单元测试保持关闭 (写完就在盘上), 异步路径由 StoreAsyncTest 单独打开覆盖.
     */
    @Volatile private var async = false

    /** 写盘次数: 同一个文件通过 Store.write 写一次就 +1, 只读快照缓存据此失效. */
    private val writes = ConcurrentHashMap<String, AtomicLong>()
    private val cacheLock = Any()
    private class Cached(val stamp: Long, val len: Long, val gen: Long, val obj: JSONObject?)
    private val cache = HashMap<String, Cached>()

    // ---- 后台写盘 ----
    // queueLock 同时保护 pending / inFlight; 用 java.lang.Object 只是为了能 wait / notifyAll.
    private val queueLock = Object()
    private class Snap(val file: File, val key: String, val text: String, val gen: Long)
    private val pending = LinkedHashMap<String, Snap>()
    private var writer: Thread? = null
    private var inFlight = false
    private var failed = 0L

    /** 打开 OitApp 后调用一次: 之后的写入都不在主线程上等 fsync. */
    fun enableAsyncWrites() {
        if (!async) async = true
    }

    /** 后台写盘已经失败了几次, 给测试 / 排查用. */
    internal fun failedWrites(): Long = synchronized(queueLock) { failed }

    internal fun setAsyncWritesForTest(enabled: Boolean) {
        flush()
        async = enabled
    }

    fun readObj(f: File): JSONObject? {
        if (async) {
            // 还有没落盘的快照时以它为准: 刚写的值立刻能读到, 也不会读到写到一半的旧文件.
            val text = synchronized(queueLock) { pending[f.absolutePath]?.text }
            if (text != null) return try { JSONObject(text) } catch (e: Exception) { null }
        }
        return readFromDisk(f)
    }

    private fun readFromDisk(f: File): JSONObject? = try {
        if (f.exists()) JSONObject(f.readText(Charsets.UTF_8)) else null
    } catch (e: Exception) {
        null
    }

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

    fun write(f: File, o: JSONObject): Boolean {
        if (!async) return writeNow(f, o)
        val text = try { o.toString(1) } catch (e: Exception) { return false }
        val key = f.absolutePath
        val gen = writes.computeIfAbsent(key) { AtomicLong() }.incrementAndGet()
        synchronized(queueLock) {
            pending[key] = Snap(f, key, text, gen)
            if (writer == null) startWriterLocked()
            queueLock.notifyAll()
        }
        return true
    }

    /** 同步写一份 (写测试 / 没有打开异步时). */
    private fun writeNow(f: File, o: JSONObject): Boolean {
        val text = try { o.toString(1) } catch (e: Exception) { return false }
        val ok = writeText(f, text)
        if (ok) writes.computeIfAbsent(f.absolutePath) { AtomicLong() }.incrementAndGet()
        return ok
    }

    private fun writeText(f: File, text: String): Boolean = try {
        f.parentFile?.mkdirs()
        val tmp = File(f.path + ".tmp")
        java.io.FileOutputStream(tmp).use { out ->        // 写完 fsync 再改名: 断电不会留下半个文件
            out.write(text.toByteArray(Charsets.UTF_8))
            out.flush()
            runCatching { out.fd.sync() }
        }
        val ok = if (!tmp.renameTo(f)) {
            f.delete()
            tmp.renameTo(f)
        } else true
        ok
    } catch (e: Exception) {
        false
    }

    /** 调用方持有 queueLock. */
    private fun startWriterLocked() {
        writer = Thread({
            while (true) {
                val snap = synchronized(queueLock) {
                    while (pending.isEmpty()) queueLock.wait()
                    val first = pending.entries.first()
                    inFlight = true
                    first.value
                }
                // 写盘 / fsync 都在锁外: 解锁期间新来的写入会替换 pending, 这一份写完后再写最新的一份.
                val ok = writeText(snap.file, snap.text)
                synchronized(queueLock) {
                    if (!ok) failed++
                    val cur = pending[snap.key]
                    // 只有 pending 里还是这一代才删: 写的过程中又写了一次时, 保留新的那一份.
                    if (cur != null && cur.gen == snap.gen) pending.remove(snap.key)
                    inFlight = false
                    queueLock.notifyAll()
                }
            }
        }, "oit-store-writer").apply { isDaemon = true; start() }
    }

    /** 等后台把已经排队的写入全部落盘. 返回 false 表示超时 (写盘线程可能卡住了). */
    fun flush(timeoutMs: Long = 2_000): Boolean {
        if (!async) return true
        val deadline = System.nanoTime() + timeoutMs * 1_000_000L
        synchronized(queueLock) {
            while (pending.isNotEmpty() || inFlight) {
                val left = deadline - System.nanoTime()
                if (left <= 0L) return false
                queueLock.wait((left / 1_000_000L).coerceAtLeast(1L), (left % 1_000_000L).toInt())
            }
        }
        return true
    }

    /** 要抹掉整个数据目录前用 (重置): 丢掉还没写的旧快照, 并等正在写的那一份结束, 免得它把删掉的文件又写回来. */
    fun discardPending() {
        if (!async) return
        synchronized(queueLock) {
            pending.clear()
            while (inFlight) queueLock.wait()
        }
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
