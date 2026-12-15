package com.obliphur.oit.core

import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONObject
import kotlin.math.round

/** 题库取自桌面英语与文学课程。题目随练习保存，续答时不重新抽题。 */
internal object CourseLanguage {
    private val data by lazy { JSONObject(ToolProtocol.resource("course_language.json")) }
    private val words = Regex("[a-z]+(?:'[a-z]+)?")
    private val tokens = Regex("[a-z0-9]+(?:'[a-z]+)?")
    private val punctuation = Regex("[\\s\\p{P}]")
    fun genres() = data.getJSONArray("genres").objects()
    fun wordCount(text: String) = words.findAll(text.lowercase()).count()
    fun length(text: String) = text.count { !it.isWhitespace() }
    fun writing(unit: String) = data.getJSONObject("writing").getJSONObject(unit)
    fun reading(unit: String) = data.getJSONObject("reading").getJSONObject(unit)

    fun drill(stage: Int, exam: Boolean): List<JSONObject> {
        val bank = data.getJSONObject("english").getJSONObject(stage.toString())
        val choices = bank.getJSONArray("choices").objects().shuffled().take(if (exam) 5 else 4)
        val dictations = bank.getJSONArray("dictations").objects().shuffled().take(if (exam) 3 else 2)
        return (choices + dictations).map {
            JSONObject().put("stem", it.optString("prompt").ifBlank { tr("听写句子") }).put("english", it)
        }
    }

    fun writingRow(unit: String): JSONObject {
        val task = writing(unit)
        val stem = listOf("title", "scenario_zh", "source_excerpt", "prompt_en")
            .map { task.optString(it) }.filter { it.isNotBlank() }.joinToString("\n\n")
        return JSONObject().put("stem", stem).put("writing", task)
    }

    fun readingRow(unit: String, genre: String, excerpt: String): JSONObject {
        require(length(excerpt) >= 50)
        val spec = reading(unit)
        val prompts = spec.getJSONObject("prompts")
        return JSONObject().put("stem", spec.getString("lens") + " · " + spec.getString("objective"))
            .put("reading", JSONObject().put("genre", genre).put("excerpt", excerpt)
                .put("prompts", prompts.optJSONArray(genre) ?: prompts.getJSONArray("free"))
                .put("review", spec.getString("review_prompt")).put("contrast", spec.optString("contrast_prompt"))
                .put("min", spec.getInt("min_review_chars")))
    }

    fun anchor(excerpt: String, quote: String): Boolean {
        val source = excerpt.replace(punctuation, "").lowercase()
        val parts = quote.split(Regex("…+|\\.{2,}")).map { it.replace(punctuation, "").lowercase() }
            .filter { it.isNotBlank() }
        if (parts.isEmpty()) return false
        var offset = 0
        for (part in parts) {
            val pos = source.indexOf(part, offset)
            if (pos < 0) return false
            offset = pos + part.length
        }
        return true
    }

    fun copied(draft: String, task: JSONObject): Boolean {
        fun pairs(text: String) = words.findAll(text.lowercase()).map { it.value }.zipWithNext().toSet()
        val candidate = pairs(draft)
        if (candidate.size < 5) return false
        return listOf("source_excerpt", "natural_exemplar", "advanced_exemplar").any {
            candidate.intersect(pairs(task.optString(it))).size >= candidate.size * .72
        }
    }

    private fun normalize(text: String): List<String> {
        val substitutions = data.getJSONObject("contractions")
        return tokens.findAll(text.lowercase().replace('’', '\'').replace('‘', '\'')).flatMap {
            substitutions.optJSONArray(it.value)?.strings() ?: listOf(it.value)
        }.take(512).toList()
    }

    /** 最长公共子序列逐词对齐；只保留一个多写词的容错。 */
    fun check(item: JSONObject, response: String): CourseMark {
        if (item.has("options")) {
            val correct = item.getJSONArray("options").getString(item.getInt("answer"))
            return CourseMark(if (correct == response) 100.0 else 0.0,
                tr("正确答案") + " · " + correct + "\n" + item.getString("explanation"))
        }
        val sentence = item.getString("sentence")
        val expected = normalize(sentence)
        val actual = normalize(response)
        val dp = Array(expected.size + 1) { IntArray(actual.size + 1) }
        for (i in expected.indices.reversed()) for (j in actual.indices.reversed()) {
            dp[i][j] = if (expected[i] == actual[j]) 1 + dp[i+1][j+1] else maxOf(dp[i+1][j], dp[i][j+1])
        }
        val diff = mutableListOf<String>()
        var i = 0
        var j = 0
        var extra = 0
        while (i < expected.size || j < actual.size) {
            when {
                i < expected.size && j < actual.size && expected[i] == actual[j] -> {
                    diff.add(actual[j++])
                    i++
                }
                i < expected.size && j < actual.size && dp[i][j] == dp[i+1][j+1] ->
                    diff.add("[" + actual[j++] + " → " + expected[i++] + "]")
                j >= actual.size || (i < expected.size && dp[i+1][j] >= dp[i][j+1]) -> diff.add("[+ " + expected[i++] + "]")
                else -> {
                    diff.add("[− " + actual[j++] + "]")
                    extra++
                }
            }
        }
        val denom = expected.size + .35 * maxOf(0, extra - 1)
        val score = if (denom <= 0.0) 0.0 else round(1000 * dp[0][0] / denom) / 10
        return CourseMark(score, tr("逐词对照") + " · " + dp[0][0] + "/" + expected.size + "\n" +
            diff.joinToString(" ") + "\n" + sentence + "\n" + item.optString("hint_zh"))
    }

    fun total(rows: List<JSONObject>, gates: MutableList<String>): Double {
        if (rows.isEmpty()) {
            gates.add(tr("本题组未包含有效题目"))
            return 0.0
        }
        val (choices, dictations) = rows.partition { it.getJSONObject("english").has("options") }
        val sense = if (choices.isEmpty()) 100.0 else choices.map { it.getDouble("score") }.average()
        val listening = if (dictations.isEmpty()) 100.0 else dictations.map { it.getDouble("score") }.average()
        if (choices.isNotEmpty() && sense < 60) gates.add(tr("语感选择题正确率低于 60%"))
        if (dictations.isNotEmpty() && dictations.all { it.optString("answer").isBlank() }) gates.add(tr("听写题目全部留空"))
        val raw = when {
            choices.isNotEmpty() && dictations.isNotEmpty() -> sense * .65 + listening * .35
            choices.isNotEmpty() -> sense
            else -> listening
        }
        return round(raw * 10) / 10
    }
}
