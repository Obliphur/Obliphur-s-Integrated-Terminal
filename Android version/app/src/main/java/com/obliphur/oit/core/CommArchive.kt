package com.obliphur.oit.core

import com.obliphur.oit.core.CommMemorySearch.Row
import com.obliphur.oit.core.CommMemorySearch.TopicCard
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.RandomAccessFile
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.time.Instant
import java.time.ZoneId

/** JSONL 是唯一原文。索引仅驻留本地内存，按字节定位，聊天时只读少量候选行。 */
internal object CommArchive {
    private val validPid = Regex("[A-Za-z0-9_-]+")
    private val token = Regex("[a-z0-9_]{2,}|[一-鿿]+")
    private val generic = setOf(
        "今天", "昨天", "明天", "上次", "之前", "以前", "最近", "现在", "记得", "记不", "不记", "那个", "这个", "什么",
        "怎么", "好像", "时候", "一下", "已经", "可以", "一起", "喜欢", "还是", "就是", "真的", "我们", "你们", "他们",
        "in", "it", "the", "are", "is", "of", "for", "to", "you", "and", "my", "that", "this", "do", "we",
    )
    // 避免“今天下雪”切出“天下”这样的伪关键词。
    private val timeCue = Regex("今天|昨天|明天|上次|之前|以前|最近|现在|还记得|记不记得|那个|这个|怎么|什么|时候")
    private const val STOP = "的了呢吗啊吧呀哦嘛哈我你他她它这那在是有就不也都还把被让给和与跟对从到说又过想着得"
    private fun terms(text: String): Set<String> = buildSet {
        for (m in token.findAll(text.lowercase().replace(timeCue, " "))) {
            val s = m.value
            if (s[0] < '一') {
                if (s !in generic) add(s)
            } else for (i in 1 until s.length) {
                if (s[i - 1] in STOP || s[i] in STOP) continue
                val pair = s.substring(i - 1, i + 1)
                if (pair !in generic) add(pair)
            }
        }
    }

    private class Paths(dir: File, pid: String) {
        val log = File(File(dir, "chat_archive"), "$pid.jsonl").absoluteFile
        val cards = File(dir, "archive_index_$pid.jsonl")
        val marker = File(log.parentFile, "$pid.clear")
        fun floor(): Long {
            // 写入屏障后即使清理被中断，重启时仍须过滤旧记录。损坏的屏障拒绝读取。
            val disk = if (marker.exists()) marker.readText().trim().toLongOrNull() ?: Long.MAX_VALUE else 0L
            return maxOf(disk, pending[log] ?: 0L)
        }
    }

    private val pending = HashMap<File, Long>()
    private val cache = LinkedHashMap<File, Index>(4, 0.75f, true)
    private data class Ref(val start: Long, val bytes: Int)
    private fun visible(ts: Long, floor: Long) = floor == 0L || ts > floor
    private fun parse(line: String, floor: Long): Row? {
        val o = runCatching { JSONObject(line) }.getOrNull() ?: return null
        val role = o.optString("role")
        val ts = o.optLong("ts")
        if (!visible(ts, floor) || (role != "me" && role != "ai") || o.optBoolean("hold") || o.has("pending_reply")) return null
        val text = o.optString("text").trim()
        if (text.isEmpty()) return null
        val at = o.optString("at").ifBlank {
            if (ts > 0L) Instant.ofEpochMilli(ts).atZone(ZoneId.systemDefault()).toLocalDateTime().toString() else ""
        }
        return Row(at, ts, role, text, "archive", o.optString("uid"))
    }

    private class Index(val floor: Long) {
        var end = 0L
        var modified = 0L
        val byUid = HashMap<String, Ref>()
        // 每个哈希桶只留最近 16 条，查询时用原文复核哈希碰撞。按 UID 查证据不受此上限影响。
        private val postings = HashMap<Int, ArrayDeque<Ref>>()
        private fun bucket(word: String): Int = word.hashCode() and 0x7fff
        fun add(row: Row, ref: Ref) {
            if (row.uid.isNotBlank() && byUid.putIfAbsent(row.uid, ref) != null) return
            for (word in terms(row.text.take(2000))) {
                val queue = postings.getOrPut(bucket(word)) { ArrayDeque(4) }
                if (queue.lastOrNull() == ref) continue
                if (queue.size == 16) queue.removeFirst()
                queue.addLast(ref)
            }
        }

        fun candidates(words: Set<String>): List<Ref> {
            val votes = HashMap<Ref, Int>()
            for (word in words) for (ref in postings[bucket(word)].orEmpty()) votes[ref] = (votes[ref] ?: 0) + 1
            return votes.keys.sortedWith(compareByDescending<Ref> { votes[it] }.thenByDescending { it.start }).take(24)
        }

        /** 冷启动建索引，之后从上次结束位置继续，兼容 CRLF、缺末尾换行和坏行。 */
        fun extend(file: File) {
            if (file.length() == end) return
            val line = ByteArrayOutputStream()
            fun finish(newline: Boolean) {
                val size = line.size()
                parse(line.toString("UTF-8"), floor)?.let { add(it, Ref(end, size)) }
                end += size + if (newline) 1 else 0
                line.reset()
            }
            file.inputStream().use { input ->
                input.channel.position(end)
                val data = ByteArray(32768)
                while (true) {
                    val count = input.read(data)
                    if (count <= 0) break
                    var start = 0
                    for (i in 0 until count) if (data[i] == 10.toByte()) {
                        line.write(data, start, i - start)
                        finish(true)
                        start = i + 1
                    }
                    line.write(data, start, count - start)
                }
                if (line.size() > 0) finish(false)
            }
            modified = file.lastModified()
        }

        fun fetch(file: File, refs: List<Ref>): List<Row> {
            if (refs.isEmpty()) return emptyList()
            return RandomAccessFile(file, "r").use { input ->
                refs.mapNotNull { ref ->
                    input.seek(ref.start)
                    val bytes = ByteArray(ref.bytes)
                    input.readFully(bytes)
                    parse(String(bytes, Charsets.UTF_8), floor)
                }
            }
        }
    }

    private fun index(paths: Paths): Index {
        val file = paths.log
        val floor = paths.floor()
        val idx = cache[file]?.takeIf {
            it.floor == floor && (it.end < file.length() || (it.end == file.length() && it.modified == file.lastModified()))
        } ?: Index(floor).also {
            cache[file] = it
            if (cache.size > 2) cache.remove(cache.keys.first())
        }
        idx.extend(file)
        return idx
    }

    @Synchronized fun append(dir: File, pid: String, rows: List<Row>): Int {
        if (!validPid.matches(pid)) return -1
        if (rows.isEmpty()) return 0
        val paths = Paths(dir, pid)
        return runCatching {
            val idx = index(paths)
            val seen = HashSet<String>()
            val fresh = rows.filter {
                (it.role == "me" || it.role == "ai") && it.text.isNotBlank() && visible(it.ts, idx.floor) &&
                    (it.uid.isBlank() || (it.uid !in idx.byUid && seen.add(it.uid)))
            }
            if (fresh.isEmpty()) return 0
            paths.log.parentFile?.mkdirs()
            RandomAccessFile(paths.log, "rw").use { out ->
                if (out.length() > 0) {
                    out.seek(out.length() - 1)
                    if (out.read() != 10) out.write(10)
                }
                for (r in fresh) {
                    val obj = JSONObject().put("uid", r.uid).put("ts", r.ts).put("at", r.at)
                        .put("role", r.role).put("text", r.text.trim().take(2000))
                    out.write((obj.toString() + "\n").toByteArray())
                }
            }
            idx.extend(paths.log)
            fresh.size
        }.getOrElse { cache.remove(paths.log); -1 }
    }

    @Synchronized fun quickRecall(dir: File, pid: String, query: String, exclude: Set<String>): List<Row> {
        if (!validPid.matches(pid)) return emptyList()
        val words = terms(query.takeLast(240)).toList().takeLast(24).toSet()
        if (words.isEmpty()) return emptyList()
        return runCatching {
            val paths = Paths(dir, pid)
            val idx = index(paths)
            val rows = idx.fetch(paths.log, idx.candidates(words))
            rows.filter { it.uid !in exclude }.mapNotNull { row ->
                val lower = row.text.lowercase()
                val hits = words.count { it in lower }
                if (hits >= minOf(2, words.size)) row to hits else null
            }.sortedWith(compareByDescending<Pair<Row, Int>> { it.second }.thenByDescending { it.first.ts })
                .distinctBy { it.first.text }.take(3).map { it.first }
        }.getOrDefault(emptyList())
    }

    @Synchronized fun evidence(dir: File, pid: String, uids: Set<String>): List<Row> {
        if (!validPid.matches(pid) || uids.isEmpty()) return emptyList()
        return runCatching {
            val paths = Paths(dir, pid)
            val idx = index(paths)
            idx.fetch(paths.log, uids.mapNotNull { idx.byUid[it] }).filter { it.uid in uids }
        }.getOrDefault(emptyList())
    }

    @Synchronized fun load(dir: File, pid: String): Pair<List<Row>, List<TopicCard>> {
        if (!validPid.matches(pid)) return emptyList<Row>() to emptyList()
        val paths = Paths(dir, pid)
        val floor = runCatching { paths.floor() }.getOrElse { return emptyList<Row>() to emptyList() }
        val rows = ArrayList<Row>()
        val cards = ArrayList<TopicCard>()
        if (paths.log.isFile) runCatching {
            paths.log.forEachLine { line -> parse(line, floor)?.let { rows.add(it) } }
        }
        if (paths.cards.isFile) runCatching {
            paths.cards.forEachLine { line ->
                val obj = runCatching { JSONObject(line) }.getOrNull() ?: return@forEachLine
                val topic = obj.optString("topic").trim()
                if (topic.isEmpty() || !visible(obj.optLong("ts"), floor)) return@forEachLine
                fun list(key: String): List<String> {
                    val a = obj.optJSONArray(key) ?: return emptyList()
                    return (0 until a.length()).map { a.optString(it) }.filter { it.isNotBlank() }
                }
                cards += TopicCard(obj.optString("date"), list("tags"), topic, list("source_uids"))
            }
        }
        return rows to cards
    }

    private fun replace(file: File, write: (File) -> Unit) {
        val tmp = File(file.parentFile, file.name + ".tmp")
        try {
            write(tmp)
            Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
        } finally {
            tmp.delete()
        }
    }

    @Synchronized fun clear(dir: File, pid: String, clearTs: Long) {
        if (!validPid.matches(pid) || clearTs <= 0L) return
        val paths = Paths(dir, pid)
        cache.remove(paths.log)
        val floor = maxOf(clearTs, runCatching { paths.floor() }.getOrDefault(Long.MAX_VALUE))
        pending[paths.log] = floor
        runCatching {
            paths.marker.parentFile?.mkdirs()
            replace(paths.marker) { it.writeText(floor.toString()) }
            pending.remove(paths.log)
        }
        // 延迟收到另一端清空时，本机可能已有较新的记录，只移除屏障以前的消息。
        for (file in listOf(paths.log, paths.cards)) if (file.isFile) runCatching {
            replace(file) { tmp ->
                tmp.bufferedWriter().use { out ->
                    file.forEachLine { line ->
                        val ts = runCatching { JSONObject(line).optLong("ts") }.getOrDefault(0L)
                        if (ts > floor) out.appendLine(line)
                    }
                }
            }
            if (file.length() == 0L) file.delete()
        }
    }
}
