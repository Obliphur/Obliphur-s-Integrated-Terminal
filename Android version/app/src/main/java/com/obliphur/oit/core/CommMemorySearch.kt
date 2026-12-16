package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.ln
import kotlin.math.round
import kotlin.math.sqrt

/**
 * 纯本地零费用混合记忆检索（BM25 + 中英文字符 n-gram 向量余弦相似度 + 同义词簇），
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

    fun search(
        rows: List<Row>,
        query: String = "",
        dateFrom: String = "",
        dateTo: String = "",
        limit: Int = 8,
    ): JSONObject {
        val q = query.trim()
        val dFrom = dateFrom.trim().take(10)
        val dTo = dateTo.trim().take(10)
        val lim = limit.coerceIn(1, 15)
        if (q.isEmpty() && dFrom.isEmpty() && dTo.isEmpty()) {
            return JSONObject().put("ok", false).put("error", "query、date_from、date_to 至少提供一项")
        }

        val candidates = ArrayList<Int>()
        for ((idx, r) in rows.withIndex()) {
            val day = r.at.take(10)
            if (dFrom.isNotEmpty() && (day.length < 10 || day < dFrom)) continue
            if (dTo.isNotEmpty() && (day.length < 10 || day > dTo)) continue
            candidates.add(idx)
        }

        val scored = ArrayList<Triple<Double, Long, Int>>()
        if (q.isEmpty()) {
            for (idx in candidates) scored.add(Triple(1.0, rows[idx].ts, idx))
        } else if (candidates.isNotEmpty()) {
            val qLow = q.lowercase()
            val rawParts = q.split(SPLIT_RE).map { it.trim().lowercase() }.filter { it.isNotEmpty() }
            val synWords = expandQuerySynonyms(qLow, rawParts)

            val qBm25Weights = HashMap<String, Double>()
            for (t in extractBm25Terms(qLow)) {
                qBm25Weights[t] = maxOf(qBm25Weights[t] ?: 0.0, 1.0)
            }
            for (p in rawParts) {
                if (p.length >= 2) qBm25Weights[p] = maxOf(qBm25Weights[p] ?: 0.0, 1.2)
            }
            for (sw in synWords) {
                for (t in extractBm25Terms(sw)) {
                    if (t !in qBm25Weights) qBm25Weights[t] = 0.45
                }
                if (sw !in qBm25Weights) qBm25Weights[sw] = 0.45
            }

            val qVec = HashMap<String, Double>(extractNgramVec(qLow))
            for (sw in synWords) {
                for ((feat, cnt) in extractNgramVec(sw)) {
                    if (feat !in qVec) qVec[feat] = cnt * 0.45
                }
            }

            val nDocs = candidates.size
            val docTfs = ArrayList<HashMap<String, Int>>(nDocs)
            val docLens = IntArray(nDocs)
            val docVecs = ArrayList<HashMap<String, Double>>(nDocs)
            val dfBm25 = HashMap<String, Int>()
            val dfVec = HashMap<String, Int>()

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
            }

            val avgDl = docLens.sum().toDouble() / maxOf(1, nDocs)
            val k1 = 1.5
            val b = 0.75

            val qTfidf = HashMap<String, Double>()
            var qNormSq = 0.0
            for ((feat, w) in qVec) {
                val df = dfVec[feat] ?: 0
                if (df <= 0) continue
                val idf = ln(1.0 + (nDocs + 1.0) / (df + 1.0))
                val v = w * idf
                qTfidf[feat] = v
                qNormSq += v * v
            }
            val qNorm = sqrt(qNormSq)

            for ((pos, idx) in candidates.withIndex()) {
                val row = rows[idx]
                val textLow = row.text.lowercase()

                val exactHits = rawParts.count { it in textLow }
                var exactBonus = exactHits * 2.0 + if (qLow in textLow) 3.0 else 0.0
                if (exactHits == 0 && synWords.isNotEmpty()) {
                    val synDirect = synWords.count { it in textLow }
                    if (synDirect > 0) exactBonus += minOf(2.0, synDirect * 0.9)
                }

                val tf = docTfs[pos]
                val dl = docLens[pos]
                var bm25 = 0.0
                for ((term, qw) in qBm25Weights) {
                    val f = tf[term] ?: 0
                    if (f <= 0) continue
                    val df = dfBm25[term] ?: 0
                    val idf = ln(1.0 + (nDocs - df + 0.5) / (df + 0.5))
                    val denom = f + k1 * (1.0 - b + b * dl / avgDl)
                    bm25 += qw * idf * (f * (k1 + 1.0)) / maxOf(1e-9, denom)
                }

                var cosSim = 0.0
                if (qNorm > 0.0) {
                    val vec = docVecs[pos]
                    var dot = 0.0
                    var dSq = 0.0
                    for ((feat, cnt) in vec) {
                        val df = dfVec[feat] ?: 0
                        val idf = ln(1.0 + (nDocs + 1.0) / (df + 1.0))
                        val dv = cnt * idf
                        dSq += dv * dv
                        val qv = qTfidf[feat]
                        if (qv != null) dot += qv * dv
                    }
                    if (dot > 0.0 && dSq > 0.0) {
                        cosSim = dot / (qNorm * sqrt(dSq))
                    }
                }

                val total = exactBonus + bm25 + 4.0 * cosSim
                if (total > 0.25) {
                    val rounded = round(total * 10000.0) / 10000.0
                    scored.add(Triple(rounded, row.ts, idx))
                }
            }
        }

        scored.sortWith(compareByDescending<Triple<Double, Long, Int>> { it.first }.thenByDescending { it.second })
        val arr = JSONArray()
        for ((score, _, idx) in scored.take(lim)) {
            val r = rows[idx]
            val item = JSONObject()
                .put("at", r.at.take(16).replace('T', ' '))
                .put("who", if (r.role == "me") "用户" else "你")
                .put("text", r.text.take(360))
                .put("source", r.source)
                .put("score", round(score * 100.0) / 100.0)
            if (idx > 0) {
                val prev = rows[idx - 1]
                item.put("before", (if (prev.role == "me") "用户: " else "你: ") + prev.text.take(180))
            }
            if (idx + 1 < rows.size) {
                val nxt = rows[idx + 1]
                item.put("after", (if (nxt.role == "me") "用户: " else "你: ") + nxt.text.take(180))
            }
            arr.put(item)
        }
        return JSONObject()
            .put("ok", true)
            .put("mode", "hybrid")
            .put("total_searched", rows.size)
            .put("matched", scored.size)
            .put("results", arr)
    }
}
