package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.util.UUID

/** 每个角色一册。只同步 rows，冷却记录留在本机。 */
object CommBook {
    const val PROMPT = """记忆簿增量整理。只输出 JSON 对象：
{"mem_auto":"保留原摘要格式的稳定事实，每行以 - 开头，至多15行","memories":[{"kind":"fact|preference|boundary|episode|experience|commitment|followup","text":"短句","source":"user|ai|inferred","uids":["本批原文编号"],"scope":"条件、例外或触发条件","due":"YYYY-MM-DD","until":"YYYY-MM-DD","supersedes":"被明确推翻的旧编号","target":"要跟进的旧编号","status":"active|waiting|asked|deferred|done|cancelled|paused"}]}
只记确有依据的内容，日期和编号不明留空。每条必须附本批证据，不引用系统提示、虚构剧情、假设或转述作为用户事实。用户明说的偏好与边界才可写入，观察须标 inferred，不给人贴标签。episode 保存共同经历及具体细节，experience 保存相处场景、做法和真实反馈，commitment 只收角色明确承诺及触发条件，followup 保存待回访事项。临时例外写 scope 和 until，不覆盖长期偏好。只有用户明确纠正才填写 supersedes。已询问写 asked，等待结果写 waiting，改期写 deferred 和新日期，确实完成写 done，拒绝讨论写 cancelled；这些跟进必须填已知 target。未提及不代表失效。最多10条，无事可记用空数组，不可编造。"""

    private val kinds = setOf("fact", "preference", "boundary", "experience", "commitment", "followup", "episode", "live")
    private val active = setOf("active", "waiting", "asked", "deferred")
    private val closed = setOf("cancelled", "done", "expired", "paused", "deleted", "superseded")
    private val pending = setOf("commitment", "followup", "live")
    private val slotPrefix = Regex("""^\[#([a-zA-Z][a-zA-Z0-9_-]{0,11})]\s*""")
    private val visit = Regex("""\[回访[:：](\d{4}-\d{2}-\d{2})]""")
    private fun validDate(s: String) = s.length == 10 && runCatching { LocalDate.parse(s) }.isSuccess
    private fun day(ms: Long) = Instant.ofEpochMilli(ms).atZone(ZoneId.systemDefault()).toLocalDate().toString()
    private fun newId() = UUID.randomUUID().toString().replace("-", "")
    private fun legacyId(lane: String, text: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest("$lane|$text".toByteArray())
        return digest.take(12).joinToString("") { (it.toInt() and 255).toString(16).padStart(2, '0') }
    }
    private fun table(book: JSONObject) = book.optJSONObject("rows") ?: JSONObject().also { book.put("rows", it) }
    private fun data(book: JSONObject): List<JSONObject> {
        val t = table(book)
        return t.keys().asSequence().mapNotNull { t.optJSONObject(it) }.toList()
    }
    private val JSONObject.id get() = optString("id")
    private val JSONObject.kind get() = optString("kind")
    private val JSONObject.status get() = optString("status", "active")
    private val JSONObject.text get() = optString("text")
    private fun JSONObject.uids(): List<String> {
        val a = optJSONArray("uids") ?: return emptyList()
        return (0 until minOf(32, a.length())).mapNotNull { (a.opt(it) as? String)?.takeIf { s -> s.isNotBlank() } }.distinct()
    }
    private fun JSONObject.touch(now: Long) = put("ts", maxOf(now, optLong("ts") + 1)).put("rev", newId())
    private fun make(kind: String, text: String, source: String, now: Long, lane: String = "book", id: String = newId()): JSONObject =
        JSONObject().put("id", id).put("text", text).put("lane", lane).put("kind", kind).put("source", source)
            .put("status", "active").put("scope", "").put("uids", JSONArray()).put("supersedes", "")
            .put("count", 1).put("since", day(now)).put("until", "").put("due", "").put("asked", 0)
            .put("muted", false).put("pinned", false).put("confidence", when (source) {
                "legacy" -> 0.65; "inferred" -> 0.5; else -> 1.0
            }).touch(now)

    /** 活跃快照和历史分开。对外只给副本，防止界面更改行却没更新修订号。 */
    fun rows(book: JSONObject): List<JSONObject> = data(book).filter { it.status != "deleted" }
        .sortedWith(compareByDescending<JSONObject> { it.optLong("ts") }.thenBy { it.id }).map { JSONObject(it.toString()) }

    /** 调用方已按角色及清空时间分流。同毫秒的并发修订先看删除标记，再按修订号打破平局。 */
    fun merge(book: JSONObject, incoming: JSONObject): Boolean {
        val source = incoming.optJSONObject("rows") ?: return false
        if (book.has("clear") && book.optLong("clear") != incoming.optLong("clear")) return false
        val t = table(book)
        var changed = false
        for (id in source.keys()) {
            val row = source.optJSONObject(id) ?: continue
            if (id.isBlank() || id != row.id || row.optLong("ts") <= 0) continue
            if (row.kind !in kinds || row.status != "deleted" && row.text.isBlank() || row.text.length > 2000 ||
                    row.status !in active && row.status !in closed || row.optString("lane") !in setOf("book", "auto", "live")) continue
            val old = t.optJSONObject(id)
            if (old == null || compareValuesBy(row, old, { it.optLong("ts") }, { it.status == "deleted" }, { it.optString("rev") }) > 0) {
                t.put(id, JSONObject(row.toString()))
                changed = true
            }
        }
        return changed
    }

    private fun parseLines(raw: String) = raw.lineSequence().mapNotNull { line ->
        val body = line.trim().trimStart('-', '•', '*', '·', ' ')
        val slot = slotPrefix.find(body)?.groupValues?.get(1)?.uppercase().orEmpty()
        val text = body.replaceFirst(slotPrefix, "").trim()
        if (text.isEmpty() || "【系统记录】" in text) null else slot to text
    }.distinctBy { it.second }.toList()

    /** 短编号只属于投影视图，设备同时创建 E1 时，按稳定 ID 分配新的空位，保留两件事。 */
    private fun liveSlots(rows: List<JSONObject>): Map<String, JSONObject> {
        val slots = linkedMapOf<String, JSONObject>()
        val duplicates = mutableListOf<JSONObject>()
        rows.sortedBy { it.id }.forEach { r ->
            val slot = r.optString("slot").uppercase()
            if (r.text.startsWith("【房间地图】")) slots[""] = r
            else if (slot.isBlank() || slot in slots) duplicates.add(r) else slots[slot] = r
        }
        var n = 1
        for (r in duplicates) {
            while ("E$n" in slots) n++
            slots["E$n"] = r
        }
        return slots.toSortedMap(compareBy<String> { it.removePrefix("E").toIntOrNull() ?: 0 }.thenBy { it })
    }

    private fun visible(r: JSONObject, today: String): Boolean {
        if (r.status !in active || r.optBoolean("muted")) return false
        val until = r.optString("until")
        val since = r.optString("since")
        return (until.isEmpty() || until >= today) && (since.isEmpty() || since <= today)
    }
    private fun projectedLive(book: JSONObject, today: String) = liveSlots(data(book).filter {
        it.optString("lane") == "live" && visible(it, today)
    })
    private fun bounded(lines: Iterable<String>, limit: Int): String {
        val result = mutableListOf<String>()
        var used = 0
        for (line in lines) {
            if (used + line.length > 2000) continue
            result.add(line)
            used += line.length + 1
            if (result.size == limit) break
        }
        return result.joinToString("\n")
    }
    fun project(book: JSONObject, today: String): Pair<String, String> {
        val auto = data(book).filter { it.optString("lane") == "auto" && visible(it, today) }
            .sortedWith(compareByDescending<JSONObject> { it.optBoolean("pinned") }.thenByDescending { it.optLong("ts") }
                .thenBy { it.optInt("order") }.thenBy { it.id })
        val live = projectedLive(book, today).map { (slot, row) -> if (slot.isEmpty()) "- " + row.text else "- [#$slot] " + row.text }
        return bounded(auto.map { "- " + it.text }, 15) to bounded(live, if (live.firstOrNull()?.startsWith("- 【房间地图】") == true) 21 else 20)
    }

    /** 导入旧端摘要/工具编辑。只结束原本可见且本次确实被替换的条目，避免 20 条投影限制误删未展示项。 */
    fun importLegacy(book: JSONObject, auto: String, live: String, now: Long) {
        val today = day(now)
        val (lastAuto, lastLive) = project(book, today)
        val t = table(book)
        for ((lane, old, next) in listOf(Triple("auto", lastAuto, auto), Triple("live", lastLive, live))) {
            if (old == next) continue
            val before = parseLines(old)
            val after = parseLines(next)
            val all = data(book)
            val current = all.filter { it.optString("lane") == lane }.associateBy { it.text }
            val suppressed = all.filter { it.optBoolean("muted") || it.status == "superseded" }.map { it.text }.toSet()
            val deleted = all.mapNotNull { it.optString("digest").takeIf(String::isNotEmpty) }.toSet()
            val verified = all.filter { it.optString("lane") == "book" }.map { it.text }.toSet()
            val replaced = mutableMapOf<String, JSONObject>()
            for ((slot, text) in before) {
                val r = current[text] ?: continue
                if (after.any { it.second == text }) continue
                val corrected = lane == "live" && after.any { slot == it.first }
                if (corrected) replaced[slot] = r
                when {
                    !corrected && r.kind == "followup" -> r.put("lane", "book").put("status", "asked")
                        .put("asked", r.optInt("asked") + 1).put("due", "")
                    r.optBoolean("pinned") -> r.put("lane", "book")
                    else -> r.put("status", "superseded")
                }
                r.touch(now)
            }
            after.forEachIndexed { order, (slot, text) ->
                if (current[text]?.status in active || text in suppressed || lane == "auto" && text in verified ||
                    deleted.isNotEmpty() && legacyId("deleted", text) in deleted) return@forEachIndexed
                val id = legacyId(lane, text)
                val previous = t.optJSONObject(id)
                if (previous?.status == "deleted" || previous?.optBoolean("muted") == true) return@forEachIndexed
                val due = visit.find(text)?.groupValues?.get(1)?.takeIf(::validDate).orEmpty()
                val kind = when { lane == "auto" -> "fact"; due.isNotEmpty() -> "followup"; else -> "live" }
                t.put(id, make(kind, text, "legacy", maxOf(now, (previous?.optLong("ts") ?: 0L) + 1), lane, id).put("slot", slot).put("due", due)
                    .put("order", order).put("supersedes", replaced[slot]?.id.orEmpty()))
            }
        }
    }

    private fun safe(text: String) = text.isNotBlank() && text.length <= 260 && "【系统记录】" !in text &&
        "【房间地图】" !in text && '\n' !in text && '\r' !in text

    fun update(book: JSONObject, id: String, action: String, text: String, due: String, now: Long): Boolean {
        val t = table(book)
        val value = text.trim()
        if (action in listOf("add", "correct") && !safe(value)) return false
        if (due.isNotEmpty() && !validDate(due)) return false
        if (action == "add") {
            val r = make(if (due.isEmpty()) "fact" else "followup", value, "manual", now).put("due", due)
            t.put(r.id, r)
            return true
        }
        val old = t.optJSONObject(id) ?: return false
        if (old.status == "deleted" || old.text.startsWith("【房间地图】")) return false
        when (action) {
            "correct" -> {
                if (value == old.text) return false
                val r = make(old.kind, value, "manual", now, old.optString("lane", "book")).put("supersedes", old.id)
                    .put("slot", old.optString("slot")).put("scope", old.optString("scope")).put("due", due.ifEmpty { old.optString("due") })
                    .put("muted", old.optBoolean("muted")).put("pinned", old.optBoolean("pinned"))
                old.put("status", "superseded")
                t.put(r.id, r)
            }
            "mute", "unmute" -> old.put("muted", action == "mute")
            "pin", "unpin" -> old.put("pinned", action == "pin")
            "delete" -> old.put("digest", legacyId("deleted", old.text)).put("text", "").put("scope", "").put("status", "deleted").put("muted", true)
            "done" -> old.put("status", "done").put("due", "")
            "defer" -> {
                if (due.isBlank() || old.status !in active) return false
                old.put("due", due).put("status", "deferred").put("lane", "book")
                if (old.kind !in pending) old.put("kind", "followup")
                if (visit.containsMatchIn(old.text)) old.put("text", old.text.replace(visit, "[回访:$due]"))
            }
            else -> return false
        }
        old.touch(now)
        book.optJSONObject("cool")?.remove(id)
        return true
    }

    fun blocked(book: JSONObject): Set<String> = data(book).filter {
        it.status in setOf("deleted", "superseded", "cancelled") || it.optBoolean("muted")
    }.flatMap { it.uids() }.toSet()

    private val names = mapOf("fact" to "事实", "preference" to "偏好", "boundary" to "边界", "episode" to "共同经历",
        "experience" to "相处经验", "commitment" to "角色的承诺", "followup" to "回访", "live" to "近期事项")
    private val terms = Regex("""[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}""")
    private val stop = setOf("今天", "最近", "之前", "还有", "那个", "什么", "喜欢", "我们", "觉得", "想起", "记得", "用户", "怎么", "一下", "刚才", "明天", "这个", "昨天", "现在")
    private fun words(text: String): Set<String> = terms.findAll(text.lowercase()).flatMap {
        val s = it.value
        if (s[0] >= '\u4e00') s.windowed(2).asSequence() else sequenceOf(s)
    }.filterNot { it in stop }.toSet()

    /** 冷却仅用于本机候选筛选，不更改逐条同步版本。未命中不因“最近”或“重要”强塞普通旧事。 */
    fun recall(book: JSONObject, query: String, today: String, now: Long): String {
        val cues = words(query.takeLast(512))
        val cool = book.optJSONObject("cool") ?: JSONObject().also { book.put("cool", it) }
        val ranked = data(book).mapNotNull { r ->
            if (!visible(r, today) || r.optString("lane") != "book") return@mapNotNull null
            val due = r.optString("due")
            val ready = r.kind in pending && due.isNotEmpty() && due <= today && r.status != "asked"
            val fixed = r.kind == "boundary" || r.optBoolean("pinned")
            if (!fixed && cool.has(r.id) && now - cool.optLong(r.id) in 0L until 21_600_000L) return@mapNotNull null
            if (r.status == "deferred" && !ready) return@mapNotNull null
            val hints = words(r.text + " " + r.optString("scope"))
            val hits = cues.count { it in hints }
            if (!fixed && !ready && hits == 0) return@mapNotNull null
            val age = maxOf(0L, now - r.optLong("ts")) / 86_400_000.0
            val lifetime = when (r.kind) { "episode" -> 365.0; "experience", "preference" -> 120.0; "live" -> 7.0; else -> 60.0 }
            val weight = (if (fixed) 3.0 else 0.0) + (if (ready) 4.0 else 0.0) + hits.coerceAtMost(6) * 0.45 +
                r.optDouble("confidence", 0.65).coerceIn(0.0, 1.0) + minOf(5, r.optInt("count")) * 0.1 + 1.0 / (1.0 + age / lifetime)
            weight to r
        }.sortedWith(compareByDescending<Pair<Double, JSONObject>> { it.first }.thenBy { it.second.id }).take(3)
        return ranked.joinToString("\n") { (_, r) ->
            cool.put(r.id, now)
            buildString {
                append("- 【").append(names[r.kind]).append("】")
                if (r.optString("source") == "inferred") append("仅为推测，需核对。")
                if (r.status == "asked") append("已经问过，勿重复追问。")
                if (r.status == "waiting") append("等待结果。")
                if (r.optString("due").isNotBlank()) append(r.optString("due")).append(' ')
                append(r.text.take(180))
                if (r.optString("scope").isNotBlank()) append("（").append(r.optString("scope").take(80)).append("）")
            }
        }
    }

    fun context(book: JSONObject): String = data(book).filter { it.status in active && !it.optBoolean("muted") }
        .sortedWith(compareByDescending<JSONObject> { it.kind in pending }.thenByDescending { it.optLong("ts") })
        .take(32).joinToString("\n", "\n已有编号（只用于核对变更）\n") { r ->
            listOf(r.id, r.kind, r.status, r.text.take(100), r.optString("scope").take(60), r.optString("due")).joinToString(" ")
        }

    private fun JSONObject.date(key: String) = optString(key).takeIf(::validDate).orEmpty()
    private fun JSONObject.protected() = status !in active || optBoolean("pinned") || optBoolean("muted") || optString("source") == "manual"
    private fun JSONObject.extend(ids: List<String>) = JSONArray((uids() + ids).distinct().takeLast(16))

    /** 只承认本次送入整理器的 UID；重复批次不能增加确认次数或再次推进回访。 */
    fun ingest(book: JSONObject, reply: String, evidence: Map<String, String>, now: Long): String {
        val raw = reply.trim()
        if (!raw.contains('{') && !raw.startsWith('[')) return raw
        val parsed = runCatching { JSONObject(raw.substring(raw.indexOf('{'), raw.lastIndexOf('}') + 1)) }.getOrNull() ?: return ""
        val summary = (parsed.opt("mem_auto") as? String).orEmpty()
        val items = parsed.optJSONArray("memories") ?: return summary
        val t = table(book)
        val deny = blocked(book)
        for (i in 0 until minOf(items.length(), 10)) {
            val item = items.optJSONObject(i) ?: continue
            val ids = item.uids().take(8)
            if (ids.isEmpty() || ids.any { it in deny || evidence[it] !in setOf("me", "ai") }) continue
            val roles = ids.mapNotNull { evidence[it] }.toSet()
            val source = item.optString("source")
            if (source !in listOf("user", "ai", "inferred") || source == "user" && "me" !in roles || source == "ai" && "ai" !in roles) continue
            var due = item.date("due")
            val target = item.optString("target")
            if (target.isNotEmpty()) {
                val r = t.optJSONObject(target) ?: continue
                if (r.protected() || r.kind !in setOf("commitment", "followup") || source == "inferred" ||
                    item.status !in setOf("asked", "waiting", "deferred", "done", "cancelled") || ids.all { it in r.uids() }) continue
                if (item.status in listOf("waiting", "deferred") && due.isEmpty()) due = LocalDate.parse(day(now)).plusDays(3).toString()
                r.put("status", item.status).put("due", due).put("lane", "book").put("uids", r.extend(ids))
                    .put("asked", r.optInt("asked") + if (item.status == "asked") 1 else 0).touch(now)
                book.optJSONObject("cool")?.remove(target)
                continue
            }
            val kind = item.kind
            val text = item.text.trim()
            if (!safe(text) || kind !in kinds || kind == "live" || kind == "commitment" && source != "ai") continue
            if (kind in setOf("fact", "boundary", "preference", "experience") && "me" !in roles) continue
            if (kind in setOf("boundary", "followup") && source == "inferred") continue
            val supersedes = item.optString("supersedes")
            val old = t.optJSONObject(supersedes)
            if (supersedes.isNotBlank() && (old == null || old.protected() || source != "user")) continue
            val digest = legacyId("deleted", text)
            if (data(book).any { it.text == text && it.optBoolean("muted") || it.optString("digest") == digest }) continue
            val id = legacyId("book", "$kind|$text")
            val prev = t.optJSONObject(id)
            if (prev != null && (prev.protected() || ids.all { it in prev.uids() })) continue
            val since = item.date("since").ifBlank { prev?.date("since").orEmpty().ifBlank { day(now) } }
            val until = item.date("until")
            if (until.isNotEmpty() && until < since) continue
            if (old != null && id != supersedes) old.put("status", "superseded").touch(now)
            val count = (prev?.optInt("count") ?: 0) + 1
            val r = make(kind, text, source, maxOf(now, (prev?.optLong("ts") ?: 0L) + 1), id = id)
                .put("uids", prev?.extend(ids) ?: JSONArray(ids)).put("scope", item.optString("scope").replace('\n', ' ').take(140))
                .put("count", count).put("since", since).put("until", until).put("due", due)
                .put("supersedes", supersedes.ifEmpty { prev?.optString("supersedes").orEmpty() })
                .put("status", if (kind in pending) "waiting" else "active")
                .put("confidence", if (source == "inferred") minOf(0.8, 0.35 + count * 0.1) else 0.95)
            t.put(id, r)
            // 同一事实有原文证据后，以结构化记录为准，避免旧摘要绕过静音或纠正。
            val legacy = t.optJSONObject(legacyId("auto", text))
            if (legacy != null && legacy.status in active && !legacy.optBoolean("pinned")) {
                legacy.put("status", "superseded").touch(now)
            }
        }
        return summary
    }
}
