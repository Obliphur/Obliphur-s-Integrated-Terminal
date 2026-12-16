package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.math.abs
import kotlin.math.ln
import kotlin.math.round
import kotlin.math.sqrt

/**
 * 纯本地零费用进阶混合记忆检索：
 * 对话回合分块（Session Chunk）+ RRF 倒数排名融合（精确/BM25/n-gram余弦/同义词簇/多路 queries/话题索引卡），
 * 与桌面端 comm/comm_memory.py 的 search_memory_archive 保持算法一致。
 */
object CommMemorySearch {
    data class Row(
        val at: String,
        val ts: Long,
        val role: String,
        val text: String,
        val source: String = "recent",
    )

    data class TopicCard(
        val date: String,
        val tags: List<String>,
        val topic: String,
    )

    fun loadArchive(dir: File, pid: String): Pair<List<Row>, List<TopicCard>> {
        val safe = pid.replace(Regex("[^A-Za-z0-9_-]"), "")
        if (safe.isEmpty()) return emptyList<Row>() to emptyList()
        val rows = ArrayList<Row>()
        val archive = File(File(dir, "chat_archive"), "$safe.jsonl")
        if (archive.isFile) runCatching {
            archive.forEachLine(Charsets.UTF_8) { line ->
                runCatching {
                    val o = JSONObject(line)
                    val role = o.optString("role")
                    val text = o.optString("text").trim()
                    if (role == "me" || role == "ai") if (text.isNotEmpty()) rows += Row(o.optString("at"), o.optLong("ts"), role, text, "archive")
                }
            }
        }
        val cards = ArrayList<TopicCard>()
        val index = File(dir, "archive_index_$safe.jsonl")
        if (index.isFile) runCatching {
            index.forEachLine(Charsets.UTF_8) { line ->
                runCatching {
                    val o = JSONObject(line)
                    val topic = o.optString("topic").trim()
                    if (topic.isNotEmpty()) {
                        val tags = ArrayList<String>(); val a = o.optJSONArray("tags")
                        if (a != null) for (i in 0 until a.length()) tags += a.optString(i)
                        cards += TopicCard(o.optString("date"), tags, topic)
                    }
                }
            }
        }
        return rows to cards
    }

    private val EN_STOP = setOf(
        "the", "a", "an", "is", "are", "was", "were", "be", "to", "of", "in", "on", "at", "for",
        "and", "or", "my", "me", "you", "your", "it", "that", "this", "with", "as", "by", "from",
    )
    private val ZH_STOP_CHAR = "的了呢吗啊吧呀哦嘛哈我你他她它这那在是有就不也都还把被让给和与跟对从到说".toSet()
    private val EN_TOKEN_RE = Regex("[a-z0-9_]+")
    private val ZH_RUN_RE = Regex("[\\u4e00-\\u9fff]+")
    private val SPLIT_RE = Regex("[\\s,，、;；]+")

    private val SYNONYM_CLUSTERS: List<List<String>> = listOf(
        listOf("难过", "伤心", "低落", "沮丧", "崩溃", "心态崩", "委屈", "哭", "流泪", "郁闷", "绝望", "心碎", "sad", "cry"),
        listOf("开心", "高兴", "快乐", "兴奋", "愉悦", "好心情", "喜悦", "满足", "happy", "excited"),
        listOf("焦虑", "紧张", "不安", "压力", "内耗", "烦躁", "恐慌", "崩溃", "头大", "anxiety", "stress"),
        listOf("熬夜", "失眠", "睡不着", "晚睡", "通宵", "没睡好", "困", "犯困", "早睡", "睡觉", "insomnia", "sleep"),
        listOf("吵架", "生气", "冒犯", "道歉", "对不起", "原谅", "和好", "冷战", "误会", "赔罪"),
        listOf("练琴", "弹琴", "钢琴", "乐谱", "曲子", "演奏", "肖邦", "练习", "midi", "piano", "music"),
        listOf("读书", "看书", "共读", "小说", "章节", "批注", "书单", "文学", "reading", "book"),
        listOf("告白", "表白", "喜欢", "恋爱", "在一起", "亲密", "约会", "恋人", "心动", "love", "confess"),
        listOf("学习", "复习", "考试", "成绩", "作业", "写题", "专注", "刷题", "期末", "模考", "study", "exam"),
        listOf("生病", "感冒", "发烧", "头疼", "头痛", "不舒服", "医院", "吃药", "咳嗽", "sick", "fever"),
        listOf("吃饭", "晚饭", "午饭", "早饭", "早餐", "午餐", "晚餐", "饿了", "美食", "外卖", "做饭"),
        listOf("孤独", "寂寞", "孤单", "陪我", "陪伴", "想你", "想念", "lonely", "miss"),
        listOf("拖延", "自律", "说教", "习惯", "计划", "摆烂", "坚持", "目标", "打卡", "合约"),
        listOf("运动", "跑步", "健身", "散步", "锻炼", "体育", "workout", "run"),
        listOf("天气", "下雨", "下雪", "晴天", "降温", "冷", "热", "台风", "雨天"),
        listOf("旅行", "旅游", "出游", "出门", "外出", "逛街", "风景", "拍照"),
        listOf("朋友", "同学", "室友", "舍友", "老师", "家人", "父母", "爸妈"),
        listOf("音乐", "听歌", "歌单", "旋律", "耳机", "原声", "钢琴曲", "作曲"),
        listOf("天文", "星空", "星星", "流星", "月亮", "望远镜", "星座", "夜空"),
        listOf("画画", "绘画", "设计", "配色", "排版", "数位板", "插画", "美术"),
        listOf("编程", "写代码", "代码", "bug", "调试", "开发", "程序", "python", "kotlin"),
        listOf("梦", "做梦", "噩梦", "梦到", "梦见", "美梦", "dream"),
        listOf("约定", "承诺", "拉钩", "答应", "放鸽子", "失约", "纪念日", "生日"),
        listOf("累", "疲惫", "好累", "疲倦", "耗尽", "休息", "放松", "喘口气", "tired"),
    )

    private fun extractBm25Terms(text: String): List<String> {
        val low = text.lowercase()
        val out = ArrayList<String>()
        for (m in EN_TOKEN_RE.findAll(low)) {
            val tok = m.value
            if (tok in EN_STOP) continue
            if (tok.length == 1 && !tok[0].isDigit()) continue
            out.add(tok)
        }
        for (m in ZH_RUN_RE.findAll(low)) {
            val run = m.value
            val n = run.length
            if (n == 1) {
                if (run[0] !in ZH_STOP_CHAR) out.add(run)
            } else {
                for (i in 0 until n - 1) {
                    val bg = run.substring(i, i + 2)
                    if (!(bg[0] in ZH_STOP_CHAR && bg[1] in ZH_STOP_CHAR)) out.add(bg)
                }
                if (n in 2..4) out.add(run)
            }
        }
        return out
    }

    private fun extractNgramVec(text: String): HashMap<String, Double> {
        val low = text.lowercase()
        val vec = HashMap<String, Double>()
        for (m in EN_TOKEN_RE.findAll(low)) {
            val tok = m.value
            if (tok in EN_STOP || (tok.length == 1 && !tok[0].isDigit())) continue
            vec["e:$tok"] = (vec["e:$tok"] ?: 0.0) + 1.0
            if (tok.length >= 4) {
                for (i in 0..tok.length - 3) {
                    val k = "e3:${tok.substring(i, i + 3)}"
                    vec[k] = (vec[k] ?: 0.0) + 0.6
                }
            }
        }
        for (m in ZH_RUN_RE.findAll(low)) {
            val run = m.value
            val n = run.length
            if (n == 1) {
                if (run[0] !in ZH_STOP_CHAR) vec["z1:$run"] = (vec["z1:$run"] ?: 0.0) + 0.7
                continue
            }
            for (i in 0 until n - 1) {
                val bg = run.substring(i, i + 2)
                if (!(bg[0] in ZH_STOP_CHAR && bg[1] in ZH_STOP_CHAR)) {
                    val k = "z2:$bg"
                    vec[k] = (vec[k] ?: 0.0) + 1.0
                }
            }
            for (i in 0 until n - 2) {
                val k = "z3:${run.substring(i, i + 3)}"
                vec[k] = (vec[k] ?: 0.0) + 0.8
            }
        }
        return vec
    }

    private fun expandQuerySynonyms(queryLow: String, rawTerms: List<String>): List<String> {
        val expanded = ArrayList<String>()
        val seen = HashSet<String>()
        for (cluster in SYNONYM_CLUSTERS) {
            if (cluster.any { it in queryLow }) {
                for (w in cluster) {
                    if (w !in queryLow && seen.add(w)) expanded.add(w)
                }
            }
        }
        if (expanded.isEmpty() && rawTerms.isNotEmpty()) {
            for (cluster in SYNONYM_CLUSTERS) {
                if (cluster.any { w -> rawTerms.any { t -> w == t || (w.length >= 2 && w in t) } }) {
                    for (w in cluster) {
                        if (w !in queryLow && seen.add(w)) expanded.add(w)
                    }
                }
            }
        }
        return expanded
    }

    private fun rrfAdd(acc: HashMap<Int, Double>, pairs: MutableList<Pair<Double, Int>>, weight: Double, k: Double = 20.0) {
        if (pairs.isEmpty() || weight <= 0.0) return
        pairs.sortByDescending { it.first }
        for ((i, pair) in pairs.withIndex()) {
            if (pair.first <= 0.0) break
            val rank = i + 1
            acc[pair.second] = (acc[pair.second] ?: 0.0) + weight / (k + rank)
        }
    }

    private fun sessionChunkText(rows: List<Row>, idx: Int, gapMs: Long = 5L * 60L * 1000L): String {
        val cur = rows[idx]
        val parts = ArrayList<String>(3)
        if (idx > 0) {
            val prev = rows[idx - 1]
            if (prev.role != cur.role && (cur.ts <= 0L || prev.ts <= 0L || abs(cur.ts - prev.ts) <= gapMs)) {
                prev.text.trim().take(400).takeIf { it.isNotEmpty() }?.let { parts.add(it) }
            }
        }
        cur.text.trim().take(800).takeIf { it.isNotEmpty() }?.let { parts.add(it) }
        if (idx + 1 < rows.size) {
            val nxt = rows[idx + 1]
            if (nxt.role != cur.role && (cur.ts <= 0L || nxt.ts <= 0L || abs(nxt.ts - cur.ts) <= gapMs)) {
                nxt.text.trim().take(400).takeIf { it.isNotEmpty() }?.let { parts.add(it) }
            }
        }
        return parts.joinToString("\n")
    }

    fun search(
        rows: List<Row>,
        query: String = "",
        queries: List<String> = emptyList(),
        dateFrom: String = "",
        dateTo: String = "",
        limit: Int = 8,
        topicCards: List<TopicCard> = emptyList(),
    ): JSONObject {
        val q = query.trim()
        val extraQs = queries.map { it.trim().take(80) }.filter { it.isNotEmpty() }.take(6)
        val allQueries = buildList {
            if (q.isNotEmpty()) add(q)
            for (x in extraQs) if (x != q) add(x)
        }
        val qCombined = allQueries.joinToString(" ").trim()
        val dFrom = dateFrom.trim().take(10)
        val dTo = dateTo.trim().take(10)
        val lim = limit.coerceIn(1, 15)
        if (qCombined.isEmpty() && dFrom.isEmpty() && dTo.isEmpty()) {
            return JSONObject().put("ok", false).put("error", "query、queries、date_from、date_to 至少提供一项")
        }

        val candidates = ArrayList<Int>()
        for ((idx, r) in rows.withIndex()) {
            val day = r.at.take(10)
            if (dFrom.isNotEmpty() && (day.length < 10 || day < dFrom)) continue
            if (dTo.isNotEmpty() && (day.length < 10 || day > dTo)) continue
            candidates.add(idx)
        }

        val matchedCards = ArrayList<TopicCard>()
        val boostedDays = HashMap<String, Int>()
        val scored = ArrayList<Triple<Double, Long, Int>>()

        if (qCombined.isEmpty()) {
            for (idx in candidates) scored.add(Triple(1.0, rows[idx].ts, idx))
            for (c in topicCards) {
                val cday = c.date.take(10)
                if (dFrom.isNotEmpty() && (cday.length < 10 || cday < dFrom)) continue
                if (dTo.isNotEmpty() && (cday.length < 10 || cday > dTo)) continue
                matchedCards.add(c)
            }
        } else if (candidates.isNotEmpty() || topicCards.isNotEmpty()) {
            val qLow = qCombined.lowercase()
            val rawParts = ArrayList<String>()
            val seenRaw = HashSet<String>()
            for (qi in allQueries) {
                for (t in qi.split(SPLIT_RE)) {
                    val tl = t.trim().lowercase()
                    if (tl.isNotEmpty() && seenRaw.add(tl)) rawParts.add(tl)
                }
            }
            val synWords = expandQuerySynonyms(qLow, rawParts)

            val qBm25Weights = HashMap<String, Double>()
            for (t in extractBm25Terms(qLow)) qBm25Weights[t] = maxOf(qBm25Weights[t] ?: 0.0, 1.0)
            for (p in rawParts) if (p.length >= 2) qBm25Weights[p] = maxOf(qBm25Weights[p] ?: 0.0, 1.2)
            for (sw in synWords) {
                for (t in extractBm25Terms(sw)) if (t !in qBm25Weights) qBm25Weights[t] = 0.45
                if (sw !in qBm25Weights) qBm25Weights[sw] = 0.45
            }

            val qVec = HashMap<String, Double>(extractNgramVec(qLow))
            for (sw in synWords) {
                for ((feat, cnt) in extractNgramVec(sw)) {
                    if (feat !in qVec) qVec[feat] = cnt * 0.45
                }
            }

            // 话题索引卡召回
            val cardScored = ArrayList<Pair<Double, TopicCard>>()
            for (card in topicCards) {
                val cday = card.date.take(10)
                if (dFrom.isNotEmpty() && (cday.length < 10 || cday < dFrom)) continue
                if (dTo.isNotEmpty() && (cday.length < 10 || cday > dTo)) continue
                val ctext = card.tags.joinToString(" ") + " " + card.topic
                val clow = ctext.lowercase()
                var cs = rawParts.count { it in clow } * 2.0 + synWords.count { it in clow } * 0.8
                val cTerms = extractBm25Terms(ctext).toSet()
                for ((t, w) in qBm25Weights) if (t in cTerms) cs += w * 0.9
                if (cs >= 0.8) cardScored.add(cs to card)
            }
            cardScored.sortByDescending { it.first }
            for ((i, pair) in cardScored.take(4).withIndex()) {
                matchedCards.add(pair.second)
                val cday = pair.second.date.take(10)
                if (cday.isNotEmpty() && cday !in boostedDays) boostedDays[cday] = i + 1
            }

            if (candidates.isNotEmpty()) {
                val nDocs = candidates.size
                val docTfs = ArrayList<HashMap<String, Int>>(nDocs)
                val docLens = IntArray(nDocs)
                val docVecs = ArrayList<HashMap<String, Double>>(nDocs)
                val chunkTexts = ArrayList<String>(nDocs)
                val chunkTfs = ArrayList<HashMap<String, Int>>(nDocs)
                val chunkLens = IntArray(nDocs)
                val chunkVecs = ArrayList<HashMap<String, Double>>(nDocs)
                val dfBm25 = HashMap<String, Int>()
                val dfVec = HashMap<String, Int>()
                val dfChunkBm25 = HashMap<String, Int>()
                val dfChunkVec = HashMap<String, Int>()

                for ((pos, idx) in candidates.withIndex()) {
                    val txt = rows[idx].text
                    val terms = extractBm25Terms(txt)
                    val tf = HashMap<String, Int>()
                    for (t in terms) tf[t] = (tf[t] ?: 0) + 1
                    docTfs.add(tf)
                    docLens[pos] = maxOf(1, terms.size)
                    for (t in tf.keys) dfBm25[t] = (dfBm25[t] ?: 0) + 1
                    val vec = extractNgramVec(txt)
                    docVecs.add(vec)
                    for (feat in vec.keys) dfVec[feat] = (dfVec[feat] ?: 0) + 1

                    val ctext = sessionChunkText(rows, idx)
                    chunkTexts.add(ctext)
                    val cterms = extractBm25Terms(ctext)
                    val ctf = HashMap<String, Int>()
                    for (t in cterms) ctf[t] = (ctf[t] ?: 0) + 1
                    chunkTfs.add(ctf)
                    chunkLens[pos] = maxOf(1, cterms.size)
                    for (t in ctf.keys) dfChunkBm25[t] = (dfChunkBm25[t] ?: 0) + 1
                    val cvec = extractNgramVec(ctext)
                    chunkVecs.add(cvec)
                    for (feat in cvec.keys) dfChunkVec[feat] = (dfChunkVec[feat] ?: 0) + 1
                }

                val avgDl = docLens.sum().toDouble() / maxOf(1, nDocs)
                val avgCdl = chunkLens.sum().toDouble() / maxOf(1, nDocs)
                val k1 = 1.5
                val b = 0.75

                fun prepQTfidf(dfMap: HashMap<String, Int>): Pair<HashMap<String, Double>, Double> {
                    val qt = HashMap<String, Double>()
                    var normSq = 0.0
                    for ((feat, w) in qVec) {
                        val df = dfMap[feat] ?: 0
                        if (df <= 0) continue
                        val idf = ln(1.0 + (nDocs + 1.0) / (df + 1.0))
                        val v = w * idf
                        qt[feat] = v
                        normSq += v * v
                    }
                    return qt to sqrt(normSq)
                }

                val (qTfidf, qNorm) = prepQTfidf(dfVec)
                val (cqTfidf, cqNorm) = prepQTfidf(dfChunkVec)

                val exactList = ArrayList<Pair<Double, Int>>()
                val bm25List = ArrayList<Pair<Double, Int>>()
                val chunkBm25List = ArrayList<Pair<Double, Int>>()
                val cosList = ArrayList<Pair<Double, Int>>()
                val chunkCosList = ArrayList<Pair<Double, Int>>()

                for ((pos, idx) in candidates.withIndex()) {
                    val row = rows[idx]
                    val textLow = row.text.lowercase()
                    val chunkLow = chunkTexts[pos].lowercase()

                    val exactHits = rawParts.count { it in textLow }
                    val chunkHits = rawParts.count { it in chunkLow }
                    var ex = exactHits * 2.0 + (chunkHits - exactHits) * 0.9 +
                        when {
                            qLow in textLow -> 3.0
                            qLow in chunkLow -> 1.5
                            else -> 0.0
                        }
                    if (exactHits == 0 && synWords.isNotEmpty()) {
                        val synDirect = synWords.count { it in textLow }
                        if (synDirect > 0) ex += minOf(2.0, synDirect * 0.9)
                    }
                    if (ex > 0.0) exactList.add(ex to idx)

                    val tf = docTfs[pos]
                    val dl = docLens[pos]
                    var bm25 = 0.0
                    for ((term, qw) in qBm25Weights) {
                        val f = tf[term] ?: 0
                        if (f <= 0) continue
                        val df = dfBm25[term] ?: 0
                        val idf = ln(1.0 + (nDocs - df + 0.5) / (df + 0.5))
                        bm25 += qw * idf * (f * (k1 + 1.0)) / maxOf(1e-9, f + k1 * (1.0 - b + b * dl / avgDl))
                    }
                    if (bm25 > 0.15) bm25List.add(bm25 to idx)

                    val ctf = chunkTfs[pos]
                    val cdl = chunkLens[pos]
                    var cbm25 = 0.0
                    for ((term, qw) in qBm25Weights) {
                        val f = ctf[term] ?: 0
                        if (f <= 0) continue
                        val df = dfChunkBm25[term] ?: 0
                        val idf = ln(1.0 + (nDocs - df + 0.5) / (df + 0.5))
                        cbm25 += qw * idf * (f * (k1 + 1.0)) / maxOf(1e-9, f + k1 * (1.0 - b + b * cdl / avgCdl))
                    }
                    if (cbm25 > 0.15) chunkBm25List.add(cbm25 to idx)

                    if (qNorm > 0.0) {
                        var dot = 0.0
                        var dSq = 0.0
                        for ((feat, cnt) in docVecs[pos]) {
                            val df = dfVec[feat] ?: 0
                            val idf = ln(1.0 + (nDocs + 1.0) / (df + 1.0))
                            val dv = cnt * idf
                            dSq += dv * dv
                            val qv = qTfidf[feat]
                            if (qv != null) dot += qv * dv
                        }
                        if (dot > 0.0 && dSq > 0.0) {
                            val cs = dot / (qNorm * sqrt(dSq))
                            if (cs > 0.05) cosList.add(cs to idx)
                        }
                    }

                    if (cqNorm > 0.0) {
                        var dot = 0.0
                        var dSq = 0.0
                        for ((feat, cnt) in chunkVecs[pos]) {
                            val df = dfChunkVec[feat] ?: 0
                            val idf = ln(1.0 + (nDocs + 1.0) / (df + 1.0))
                            val dv = cnt * idf
                            dSq += dv * dv
                            val qv = cqTfidf[feat]
                            if (qv != null) dot += qv * dv
                        }
                        if (dot > 0.0 && dSq > 0.0) {
                            val ccs = dot / (cqNorm * sqrt(dSq))
                            if (ccs > 0.05) chunkCosList.add(ccs to idx)
                        }
                    }
                }

                val rrf = HashMap<Int, Double>()
                rrfAdd(rrf, exactList, 1.35)
                rrfAdd(rrf, bm25List, 1.0)
                rrfAdd(rrf, chunkBm25List, 0.75)
                rrfAdd(rrf, cosList, 0.9)
                rrfAdd(rrf, chunkCosList, 0.7)

                if (boostedDays.isNotEmpty()) {
                    for (idx in candidates) {
                        val rank = boostedDays[rows[idx].at.take(10)] ?: continue
                        rrf[idx] = (rrf[idx] ?: 0.0) + 0.65 / (20.0 + rank)
                    }
                }

                for ((idx, v) in rrf) {
                    if (v > 0.005) {
                        val rounded = round(v * 100.0 * 10000.0) / 10000.0
                        scored.add(Triple(rounded, rows[idx].ts, idx))
                    }
                }
            }
        }

        scored.sortWith(compareByDescending<Triple<Double, Long, Int>> { it.first }.thenByDescending { it.second })
        val arr = JSONArray()
        for ((score, _, idx) in scored.take(lim)) {
            val r = rows[idx]
            fun isTurnNeighbor(other: Row): Boolean = other.role != r.role &&
                (r.ts <= 0L || other.ts <= 0L || abs(r.ts - other.ts) <= 5L * 60L * 1000L)
            val item = JSONObject()
                .put("at", r.at.take(16).replace('T', ' '))
                .put("who", if (r.role == "me") "用户" else "你")
                .put("text", r.text.take(360))
                .put("source", r.source)
                .put("score", round(score * 100.0) / 100.0)
            if (idx > 0 && isTurnNeighbor(rows[idx - 1])) {
                val prev = rows[idx - 1]
                item.put("before", (if (prev.role == "me") "用户: " else "你: ") + prev.text.take(180))
            }
            if (idx + 1 < rows.size && isTurnNeighbor(rows[idx + 1])) {
                val nxt = rows[idx + 1]
                item.put("after", (if (nxt.role == "me") "用户: " else "你: ") + nxt.text.take(180))
            }
            arr.put(item)
        }
        val out = JSONObject()
            .put("ok", true)
            .put("mode", "hybrid_rrf")
            .put("archive_count", rows.count { it.source == "archive" })
            .put("total_searched", rows.size)
            .put("matched", scored.size)
            .put("results", arr)
        if (matchedCards.isNotEmpty()) {
            val cardsArr = JSONArray()
            for (c in matchedCards.take(4)) {
                cardsArr.put(
                    JSONObject()
                        .put("date", c.date.take(10))
                        .put("tags", JSONArray(c.tags))
                        .put("topic", c.topic)
                )
            }
            out.put("topic_cards", cardsArr)
        }
        return out
    }
}
