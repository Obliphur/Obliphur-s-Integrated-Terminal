package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption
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
    // queueLock 只保护队列和结果。每个文件的写盘、删除在各自的锁内串行，慢磁盘不阻塞其他文件入队。
    private val queueLock = Object()
    internal class Write internal constructor(val file: File, val text: String) {
        val key = file.absolutePath
        var retryAt = 0L
        var failures = 0
        var result: Boolean? = null

        /** 仅在后台线程等本次写盘。失败、超时、被新快照替换或被重置时均不清除用户草稿。 */
        fun await(timeoutMs: Long = 5_000): Boolean = synchronized(queueLock) {
            val deadline = System.nanoTime() + timeoutMs * 1_000_000L
            while (result == null) {
                val left = deadline - System.nanoTime()
                if (left <= 0) return false
                queueLock.wait((left / 1_000_000L).coerceAtLeast(1L))
            }
            result == true
        }
    }
    private val pending = LinkedHashMap<String, Write>()
    private var writer: Thread? = null
    private var inFlight: Write? = null
    private var failed = 0L

    /** 打开 OitApp 后调用一次: 之后的写入都不在主线程上等 fsync. */
    fun enableAsyncWrites() {
        if (!async) async = true
    }

    /** 后台写盘已经失败了几次, 给测试 / 排查用. */
    internal fun failedWrites(): Long = synchronized(queueLock) { failed }

    internal fun setAsyncWritesForTest(enabled: Boolean) {
        if (!flush()) discardPending()
        synchronized(queueLock) { failed = 0L }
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

    /** 异步模式的 true 表示已接收；需要确认落盘的操作在后台调用 submit(...).await()。 */
    fun write(f: File, o: JSONObject): Boolean = submit(f, o) != null

    internal fun submit(f: File, o: JSONObject): Write? {
        val text = try { o.toString(1) } catch (e: Exception) { return null }
        val snap = Write(f, text)
        val generation = writes.computeIfAbsent(snap.key) { AtomicLong() }
        if (!async) {
            synchronized(generation) {
                if (!writeText(f, text)) return null
                generation.incrementAndGet()
                snap.result = true
            }
            return snap
        }
        synchronized(queueLock) {
            generation.incrementAndGet()
            pending.put(snap.key, snap)?.let { old ->
                if (old !== inFlight) old.result = false
            }
            if (writer == null) startWriterLocked()
            queueLock.notifyAll()
        }
        return snap
    }

    private val appendLock = Any()

    private fun writeText(f: File, text: String): Boolean {
        val tmp = File(f.path + ".tmp")
        return try {
            f.parentFile?.mkdirs()
            java.io.FileOutputStream(tmp).use { out ->
                out.write(text.toByteArray(Charsets.UTF_8))
                out.flush()
                out.fd.sync()
            }
            // 失败时保留上一份完好的文件，不能为重试改名先删除它；不支持 ATOMIC_MOVE 时降级普通覆盖移动。
            try {
                Files.move(tmp.toPath(), f.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
            } catch (_: java.nio.file.AtomicMoveNotSupportedException) {
                Files.move(tmp.toPath(), f.toPath(), StandardCopyOption.REPLACE_EXISTING)
            }
            true
        } catch (e: Exception) {
            // 只删普通临时文件，不误删外部/测试制造的同名障碍目录
            if (tmp.isFile) runCatching { tmp.delete() }
            false
        }
    }

    /** 在后台执行。已取走的写入若还没拿到文件锁，拿到锁时也必须重新核对快照。 */
    fun delete(f: File): Boolean {
        val key = f.absolutePath
        val generation = writes.computeIfAbsent(key) { AtomicLong() }
        synchronized(generation) {
            val old = synchronized(queueLock) { pending[key] }
            try {
                Files.deleteIfExists(f.toPath())
            } catch (e: Exception) {
                return false
            }
            synchronized(queueLock) {
                // 删除期间新提交的另一轮练习应保留。
                if (old != null && pending[key] === old) {
                    pending.remove(key)
                    old.result = false
                }
                generation.incrementAndGet()
                queueLock.notifyAll()
            }
        }
        return true
    }

    /** 失败的快照保留并退避重试，其他文件无需等待它恢复。 */
    private fun takeWrite(): Write {
        synchronized(queueLock) {
            while (true) {
                val now = System.nanoTime()
                var delay = Long.MAX_VALUE
                for (snap in pending.values) {
                    val left = snap.retryAt - now
                    if (snap.retryAt == 0L || left <= 0) {
                        inFlight = snap
                        return snap
                    }
                    delay = minOf(delay, left)
                }
                if (pending.isEmpty()) queueLock.wait()
                else queueLock.wait((delay / 1_000_000L).coerceAtLeast(1L))
            }
        }
    }

    /** 调用方持有 queueLock。 */
    private fun startWriterLocked() {
        writer = Thread({
            while (true) {
                val snap = takeWrite()
                synchronized(writes.getValue(snap.key)) {
                    val current = synchronized(queueLock) { pending[snap.key] === snap }
                    val ok = current && writeText(snap.file, snap.text)
                    synchronized(queueLock) {
                        if (current && !ok) failed++
                        if (snap.result == null) snap.result = ok
                        if (pending[snap.key] === snap) {
                            if (ok) pending.remove(snap.key)
                            else {
                                snap.failures++
                                val delayMs = (250L shl (snap.failures - 1).coerceAtMost(7)).coerceAtMost(30_000L)
                                snap.retryAt = System.nanoTime() + delayMs * 1_000_000L
                            }
                        }
                        inFlight = null
                        queueLock.notifyAll()
                    }
                }
            }
        }, "oit-store-writer").apply { isDaemon = true; start() }
    }

    /** 主动冲刷时立即重试已有失败项一次。超时或仍有失败返回 false，保留快照继续后台重试。 */
    fun flush(timeoutMs: Long = 2_000): Boolean {
        if (!async) return true
        val deadline = System.nanoTime() + timeoutMs * 1_000_000L
        synchronized(queueLock) {
            pending.values.forEach { it.retryAt = 0L }
            queueLock.notifyAll()
            while (inFlight != null || pending.values.any { it.retryAt == 0L }) {
                val left = deadline - System.nanoTime()
                if (left <= 0L) return false
                queueLock.wait((left / 1_000_000L).coerceAtLeast(1L))
            }
            return pending.isEmpty()
        }
    }

    /** 重置前取消旧写入和所有重试，等正在写的文件结束（带超时防阻塞主线程），失效待写快照的只读缓存。 */
    fun discardPending(timeoutMs: Long = 2_000) {
        if (!async) return
        val deadline = System.nanoTime() + timeoutMs * 1_000_000L
        synchronized(queueLock) {
            pending.values.forEach { it.result = false }
            pending.clear()
            inFlight?.result = false
            queueLock.notifyAll()
            while (inFlight != null) {
                val left = deadline - System.nanoTime()
                if (left <= 0L) break
                queueLock.wait((left / 1_000_000L).coerceAtLeast(1L))
            }
        }
        synchronized(cacheLock) { cache.clear() }
    }

    /** 只追加的流水 (net_requests.log, settings_changes.log …). */
    fun append(f: File, text: String) = synchronized(appendLock) {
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
