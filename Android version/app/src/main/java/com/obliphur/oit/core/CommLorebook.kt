package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Random

/**
 * 动态关键词世界书（Lorebook）纯引擎，与桌面端 comm/comm_lorebook.py 行为一致。
 *
 * 文件约定（放在 personas 目录下，不进入人设列表，也不拼进静态 System Prompt）：
 * - 全局世界书：lorebook.json（可通过 entries[].personas 白名单限定人设）
 * - 角色专属世界书：<人设去后缀名>_lorebook.json
 */
object CommLorebook {
    private const val DEFAULT_SCAN_DEPTH = 6
    private const val DEFAULT_BUDGET_CHARS = 1800
    private const val DEFAULT_MAX_ENTRIES = 6
    private const val DEFAULT_RECURSIVE_DEPTH = 2
    const val GLOBAL_NAME = "lorebook.json"
    const val SUFFIX = "_lorebook.json"

    private val REGEX_KEY_RE = Regex("^/(.*)/([ims]*)$")

    data class Conditions(
        val related: Boolean? = null,
        val burst: Boolean? = null,
        val sameRoom: Boolean? = null,
        val valenceMin: Double? = null,
        val valenceMax: Double? = null,
        val tensionMin: Double? = null,
        val tensionMax: Double? = null,
        val hours: Pair<Int, Int>? = null,
        val status: List<String> = emptyList(),
    )

    data class Context(
        val related: Boolean = false,
        val valence: Double = 0.0,
        val tension: Double = 0.0,
        val burst: Boolean = false,
        val hour: Int? = null,
        val status: String = "",
        val sameRoom: Boolean = false,
    )

    data class Entry(
        val id: String,
        val title: String,
        val keys: List<String>,
        val secondaryKeys: List<String>,
        val logic: String,
        val content: String,
        val constant: Boolean,
        val order: Int,
        val scanDepth: Int,
        val sticky: Int,
        val cooldown: Int,
        val probability: Int,
        val caseSensitive: Boolean,
        val preventRecursion: Boolean,
        val excludeRecursion: Boolean,
        val personas: List<String>,
        val conditions: Conditions? = null,
    )

    private data class Book(
        val scanDepth: Int,
        val budgetChars: Int,
        val maxEntries: Int,
        val recursiveDepth: Int,
        val entries: List<Entry>,
    )

    class State {
        var turn: Int = 0
        val stickyUntil: MutableMap<String, Int> = HashMap()
        val cooldownUntil: MutableMap<String, Int> = HashMap()
    }

    private data class CacheItem(val sig: String, val book: Book)
    private val fileCache = HashMap<String, CacheItem>()

    private fun parseKeyList(raw: Any?): List<String> = when (raw) {
        is String -> raw.split(Regex("[,，\\n]+")).map { it.trim() }.filter { it.isNotEmpty() }
        is JSONArray -> (0 until raw.length()).mapNotNull { i ->
            raw.optString(i, "").trim().takeIf { it.isNotEmpty() }
        }
        else -> emptyList()
    }

    private fun parseLogic(raw: Any?): String {
        if (raw is Number) {
            return when (raw.toInt()) {
                1 -> "not_all"
                2 -> "not_any"
                3 -> "and_all"
                else -> "and_any"
            }
        }
        val s = raw?.toString()?.trim()?.lowercase()?.replace('-', '_') ?: ""
        return if (s in setOf("and_any", "and_all", "not_any", "not_all")) s else "and_any"
    }

    private fun intOpt(obj: JSONObject, keys: Array<String>, default: Int, lo: Int, hi: Int): Int {
        for (k in keys) {
            if (!obj.has(k) || obj.isNull(k)) continue
            val v = obj.opt(k)
            val parsed = when (v) {
                is Number -> v.toInt()
                is String -> v.trim().toIntOrNull()
                else -> null
            }
            if (parsed != null) return parsed.coerceIn(lo, hi)
        }
        return default
    }

    private fun normalizeEntry(raw: Any?, fallbackId: String): Entry? {
        val obj = raw as? JSONObject ?: return null
        val content = obj.optString("content", "").trim()
        if (content.isEmpty()) return null
        if (obj.optBoolean("disable", false)) return null
        if (obj.has("enabled") && !obj.optBoolean("enabled", true)) return null

        val eid = (obj.optString("id", "").ifBlank { obj.optString("uid", "") }).trim().take(64).ifEmpty { fallbackId }
        val title = (obj.optString("title", "").ifBlank { obj.optString("comment", "") }).trim().take(80)
        val keys = parseKeyList(if (obj.has("keys")) obj.opt("keys") else obj.opt("key"))
        val secondaryKeys = parseKeyList(if (obj.has("secondary_keys")) obj.opt("secondary_keys") else obj.opt("keysecondary"))
        val logic = parseLogic(
            when {
                obj.has("selective_logic") -> obj.opt("selective_logic")
                obj.has("selectiveLogic") -> obj.opt("selectiveLogic")
                else -> obj.opt("logic")
            }
        )
        val constant = obj.optBoolean("constant", false)
        if (!constant && keys.isEmpty()) return null

        val order = intOpt(obj, arrayOf("order", "priority", "insertion_order"), 100, -10000, 10000)
        val scanDepth = intOpt(obj, arrayOf("scan_depth", "scanDepth"), 0, 0, 50)
        val sticky = intOpt(obj, arrayOf("sticky"), 0, 0, 30)
        val cooldown = intOpt(obj, arrayOf("cooldown"), 0, 0, 50)
        var probability = intOpt(obj, arrayOf("probability"), 100, 0, 100)
        if (obj.has("useProbability") && !obj.optBoolean("useProbability", true)) probability = 100
        val caseSensitive = obj.optBoolean("case_sensitive", obj.optBoolean("caseSensitive", false))
        val preventRecursion = obj.optBoolean("prevent_recursion", obj.optBoolean("preventRecursion", false))
        val excludeRecursion = obj.optBoolean("exclude_recursion", obj.optBoolean("excludeRecursion", false))
        val personas = parseKeyList(obj.opt("personas")).map { it.lowercase() }
        val condObj = obj.optJSONObject("conditions")
        val conditions = if (condObj != null) parseConditions(condObj) else null

        return Entry(
            id = eid,
            title = title,
            keys = keys,
            secondaryKeys = secondaryKeys,
            logic = logic,
            content = content,
            constant = constant,
            order = order,
            scanDepth = scanDepth,
            sticky = sticky,
            cooldown = cooldown,
            probability = probability,
            caseSensitive = caseSensitive,
            preventRecursion = preventRecursion,
            excludeRecursion = excludeRecursion,
            personas = personas,
            conditions = conditions,
        )
    }

    private fun parseConditions(raw: JSONObject): Conditions? {
        val related = if (raw.has("related") && !raw.isNull("related")) raw.optBoolean("related") else null
        val burst = if (raw.has("burst") && !raw.isNull("burst")) raw.optBoolean("burst") else null
        val sameRoom = if (raw.has("same_room") && !raw.isNull("same_room")) raw.optBoolean("same_room") else null
        fun dbl(k: String): Double? = if (raw.has(k) && !raw.isNull(k)) raw.optDouble(k).takeIf { !it.isNaN() } else null
        val vMin = dbl("valence_min")
        val vMax = dbl("valence_max")
        val tMin = dbl("tension_min")
        val tMax = dbl("tension_max")
        var hours: Pair<Int, Int>? = null
        val hArr = raw.optJSONArray("hours")
        if (hArr != null && hArr.length() == 2) {
            val h0 = ((hArr.optInt(0, -1) % 24) + 24) % 24
            val h1 = ((hArr.optInt(1, -1) % 24) + 24) % 24
            hours = h0 to h1
        }
        val status = parseKeyList(raw.opt("status")).map { it.lowercase() }
        if (related == null && burst == null && sameRoom == null && vMin == null && vMax == null &&
            tMin == null && tMax == null && hours == null && status.isEmpty()
        ) return null
        return Conditions(related, burst, sameRoom, vMin, vMax, tMin, tMax, hours, status)
    }

    private fun conditionsMet(entry: Entry, ctx: Context?): Boolean {
        val c = entry.conditions ?: return true
        if (ctx == null) return false
        if (c.related != null && ctx.related != c.related) return false
        if (c.burst != null && ctx.burst != c.burst) return false
        if (c.sameRoom != null && ctx.sameRoom != c.sameRoom) return false
        if (c.valenceMin != null && ctx.valence < c.valenceMin) return false
        if (c.valenceMax != null && ctx.valence > c.valenceMax) return false
        if (c.tensionMin != null && ctx.tension < c.tensionMin) return false
        if (c.tensionMax != null && ctx.tension > c.tensionMax) return false
        if (c.hours != null) {
            val hRaw = ctx.hour ?: return false
            val h = ((hRaw % 24) + 24) % 24
            val (h0, h1) = c.hours
            val ok = if (h0 <= h1) h in h0..h1 else (h >= h0 || h <= h1)
            if (!ok) return false
        }
        if (c.status.isNotEmpty()) {
            val cur = ctx.status.trim().lowercase()
            if (cur.isEmpty() || cur !in c.status) return false
        }
        return true
    }

    private fun parseBookText(rawText: String, sourceTag: String): Book? {
        val trimmed = rawText.trim()
        if (trimmed.isEmpty()) return null
        var scanDepth = DEFAULT_SCAN_DEPTH
        var budgetChars = DEFAULT_BUDGET_CHARS
        var maxEntries = DEFAULT_MAX_ENTRIES
        var recursiveDepth = DEFAULT_RECURSIVE_DEPTH
        val rawEntries = ArrayList<Pair<String, Any?>>()

        if (trimmed.startsWith("[")) {
            val arr = runCatching { JSONArray(trimmed) }.getOrNull() ?: return null
            for (i in 0 until arr.length()) rawEntries.add("$sourceTag:$i" to arr.opt(i))
        } else if (trimmed.startsWith("{")) {
            val obj = runCatching { JSONObject(trimmed) }.getOrNull() ?: return null
            scanDepth = intOpt(obj, arrayOf("scan_depth", "scanDepth"), DEFAULT_SCAN_DEPTH, 1, 50)
            budgetChars = intOpt(obj, arrayOf("budget_chars", "budgetChars"), DEFAULT_BUDGET_CHARS, 200, 12000)
            maxEntries = intOpt(obj, arrayOf("max_entries", "maxEntries"), DEFAULT_MAX_ENTRIES, 1, 24)
            recursiveDepth = intOpt(obj, arrayOf("recursive_depth", "recursiveDepth"), DEFAULT_RECURSIVE_DEPTH, 0, 5)
            when (val ent = obj.opt("entries")) {
                is JSONArray -> for (i in 0 until ent.length()) rawEntries.add("$sourceTag:$i" to ent.opt(i))
                is JSONObject -> {
                    val keys = ent.keys()
                    while (keys.hasNext()) {
                        val k = keys.next()
                        rawEntries.add("$sourceTag:$k" to ent.opt(k))
                    }
                }
            }
        } else return null

        val entries = rawEntries.mapNotNull { (fid, item) -> normalizeEntry(item, fid) }
        return Book(scanDepth, budgetChars, maxEntries, recursiveDepth, entries)
    }

    private fun loadBookFile(file: File, sourceTag: String): Book? {
        if (!file.isFile) return null
        val path = file.absolutePath
        val sig = "${file.lastModified()}|${file.length()}"
        synchronized(fileCache) {
            val cached = fileCache[path]
            if (cached != null && cached.sig == sig) return cached.book
        }
        val text = runCatching { file.readText(Charsets.UTF_8) }.getOrNull() ?: return null
        val book = parseBookText(text, sourceTag) ?: return null
        synchronized(fileCache) {
            fileCache[path] = CacheItem(sig, book)
        }
        return book
    }

    private fun keyMatches(key: String, text: String, textLow: String, caseSensitive: Boolean): Boolean {
        if (key.isEmpty()) return false
        val m = REGEX_KEY_RE.matchEntire(key)
        if (m != null) {
            val pattern = m.groupValues[1]
            val flagStr = m.groupValues[2]
            val opts = HashSet<RegexOption>()
            if ('i' in flagStr || !caseSensitive) opts.add(RegexOption.IGNORE_CASE)
            if ('m' in flagStr) opts.add(RegexOption.MULTILINE)
            if ('s' in flagStr) opts.add(RegexOption.DOT_MATCHES_ALL)
            return runCatching { Regex(pattern, opts).containsMatchIn(text) }.getOrDefault(false)
        }
        return if (caseSensitive) key in text else key.lowercase() in textLow
    }

    private fun entryMatchesText(entry: Entry, text: String, textLow: String): Boolean {
        if (text.isEmpty()) return false
        if (entry.keys.none { keyMatches(it, text, textLow, entry.caseSensitive) }) return false
        if (entry.secondaryKeys.isEmpty()) return true
        val hits = entry.secondaryKeys.map { keyMatches(it, text, textLow, entry.caseSensitive) }
        return when (entry.logic) {
            "and_all" -> hits.all { it }
            "not_any" -> hits.none { it }
            "not_all" -> !hits.all { it }
            else -> hits.any { it }
        }
    }

    private fun personaAllowed(entry: Entry, personaName: String): Boolean {
        if (entry.personas.isEmpty()) return true
        val base = File(personaName.trim()).name
        val stem = base.substringBeforeLast('.')
        val cands = setOf(base.lowercase(), stem.lowercase())
        return entry.personas.any { it in cands }
    }

    private data class IndexedEntry(val key: String, val idx: Int, val entry: Entry)

    fun buildNote(
        personasDir: File,
        personaName: String,
        visibleTexts: List<String>,
        extraText: String = "",
        state: State? = null,
        context: Context? = null,
        rng: Random = Random(),
    ): String {
        if (!personasDir.isDirectory) return ""
        val files = ArrayList<Pair<File, String>>()
        val globalFile = File(personasDir, GLOBAL_NAME)
        if (globalFile.isFile) files.add(globalFile to "global")
        val base = File(personaName.trim()).name
        val stem = base.substringBeforeLast('.')
        if (stem.isNotEmpty()) {
            val personalFile = File(personasDir, stem + SUFFIX)
            if (personalFile.isFile) files.add(personalFile to "persona")
        }
        if (files.isEmpty()) return ""

        var scanDepth = DEFAULT_SCAN_DEPTH
        var budgetChars = DEFAULT_BUDGET_CHARS
        var maxEntries = DEFAULT_MAX_ENTRIES
        var recursiveDepth = DEFAULT_RECURSIVE_DEPTH
        val entries = ArrayList<IndexedEntry>()
        val seenIds = HashSet<String>()

        for ((file, tag) in files) {
            val book = loadBookFile(file, tag) ?: continue
            if (tag == "persona" || entries.isEmpty()) {
                scanDepth = book.scanDepth
                budgetChars = book.budgetChars
                maxEntries = book.maxEntries
                recursiveDepth = book.recursiveDepth
            }
            for (e in book.entries) {
                if (!personaAllowed(e, personaName)) continue
                val ek = "$tag:${e.id}"
                if (seenIds.add(ek)) {
                    entries.add(IndexedEntry(ek, entries.size, e))
                }
            }
        }
        if (entries.isEmpty()) return ""

        val st = state ?: State()
        st.turn += 1
        val turn = st.turn
        val extra = extraText.trim()
        val corpusCache = HashMap<Int, Pair<String, String>>()

        fun scanCorpus(depth: Int): Pair<String, String> {
            val d = if (depth > 0) depth else scanDepth
            corpusCache[d]?.let { return it }
            val tail = if (d > 0) visibleTexts.takeLast(d) else emptyList()
            val joined = (if (extra.isNotEmpty()) tail + extra else tail).joinToString("\n")
            val pair = joined to joined.lowercase()
            corpusCache[d] = pair
            return pair
        }

        val activated = LinkedHashMap<String, Pair<IndexedEntry, Boolean>>() // key -> (entry, fromSticky)

        // 1. 粘性期续挂（仍须满足状态门控）
        for (ie in entries) {
            if ((st.stickyUntil[ie.key] ?: 0) >= turn && conditionsMet(ie.entry, context)) {
                activated[ie.key] = ie to true
            }
        }

        // 2. 常驻与首轮扫描
        val newlyTriggered = ArrayList<IndexedEntry>()
        for (ie in entries) {
            if (ie.key in activated) continue
            if ((st.cooldownUntil[ie.key] ?: 0) >= turn) continue
            if (!conditionsMet(ie.entry, context)) continue
            val e = ie.entry
            val matched = if (e.constant) {
                true
            } else {
                val (txt, low) = scanCorpus(e.scanDepth)
                entryMatchesText(e, txt, low)
            }
            if (matched) {
                if (e.probability < 100 && (rng.nextInt(100) + 1) > e.probability) continue
                activated[ie.key] = ie to false
                newlyTriggered.add(ie)
            }
        }

        // 3. 递归扫描
        var frontier = newlyTriggered.filter { !it.entry.preventRecursion }
        repeat(recursiveDepth) {
            if (frontier.isEmpty()) return@repeat
            val recText = frontier.joinToString("\n") { it.entry.content }
            val recLow = recText.lowercase()
            val nextFrontier = ArrayList<IndexedEntry>()
            for (ie in entries) {
                if (ie.key in activated || ie.entry.excludeRecursion) continue
                if ((st.cooldownUntil[ie.key] ?: 0) >= turn) continue
                if (!conditionsMet(ie.entry, context)) continue
                if (entryMatchesText(ie.entry, recText, recLow)) {
                    if (ie.entry.probability < 100 && (rng.nextInt(100) + 1) > ie.entry.probability) continue
                    activated[ie.key] = ie to false
                    if (!ie.entry.preventRecursion) nextFrontier.add(ie)
                }
            }
            frontier = nextFrontier
        }

        if (activated.isEmpty()) return ""

        // 4. 按优先级排序并按字符预算截断
        val ranked = activated.values.sortedWith(
            compareBy<Pair<IndexedEntry, Boolean>> { if (it.first.entry.constant) 0 else 1 }
                .thenByDescending { it.first.entry.order }
                .thenBy { it.first.idx }
        )
        val chosen = ArrayList<Pair<IndexedEntry, Boolean>>()
        var usedChars = 0
        for (pair in ranked) {
            if (chosen.size >= maxEntries) break
            val e = pair.first.entry
            var line = if (e.title.isNotEmpty()) "- ${e.title}：${e.content}" else "- ${e.content}"
            if (chosen.isNotEmpty() && usedChars + line.length > budgetChars) continue
            if (chosen.isEmpty() && line.length > budgetChars) {
                line = line.take(maxOf(60, budgetChars - 1)) + "…"
            }
            chosen.add(pair)
            usedChars += line.length + 1
        }
        if (chosen.isEmpty()) return ""

        // 5. 更新粘性与冷却
        val lines = ArrayList<String>(chosen.size)
        for ((ie, fromSticky) in chosen) {
            val e = ie.entry
            if (!fromSticky && !e.constant) {
                if (e.sticky > 0) st.stickyUntil[ie.key] = turn + e.sticky - 1
                if (e.cooldown > 0) {
                    val cdStart = if (e.sticky > 0) turn + e.sticky - 1 else turn
                    st.cooldownUntil[ie.key] = cdStart + e.cooldown
                }
            }
            var line = if (e.title.isNotEmpty()) "- ${e.title}：${e.content}" else "- ${e.content}"
            if (line.length > budgetChars) line = line.take(maxOf(60, budgetChars - 1)) + "…"
            lines.add(line)
        }

        st.stickyUntil.entries.removeIf { it.value < turn }
        st.cooldownUntil.entries.removeIf { it.value < turn }

        return "[OIT_LOREBOOK]\n【相关设定参考（仅与当前话题相关时自然融入，不要生硬背诵或复述设定原文）】\n" + lines.joinToString("\n")
    }
}
