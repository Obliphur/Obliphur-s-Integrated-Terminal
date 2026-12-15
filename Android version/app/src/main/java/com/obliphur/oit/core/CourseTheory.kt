package com.obliphur.oit.core

import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.round

/** 使用桌面生成器导出的题库。每轮保存完整题目，更新题库后仍可续答。 */
internal object CourseTheory {
    private val bank by lazy { JSONObject(ToolProtocol.resource("course_theory.json")) }
    fun cards(unit: String) = bank.getJSONObject(unit).optJSONArray("concept_cards")?.objects().orEmpty()
    fun items(unit: String, formal: Boolean) =
        bank.getJSONObject(unit).getJSONArray(if (formal) "quiz" else "drills").objects()
}

internal class TheoryItem(val item: JSONObject) {
    val kind = item.getString("kind")
    private val target = item.getJSONObject("target")
    val choices = target.optJSONArray("choices")?.objects().orEmpty()
    val bpm = target.optInt("bpm", 100)
    private val beats = target.optJSONArray("beats")
    private val play = target.optJSONArray("play")
    val sound = buildList {
        if (beats != null) for (i in 0 until beats.length()) add(beats.getDouble(i) to listOf(72))
        if (play != null) for (i in 0 until play.length()) {
            val chord = play.optJSONArray(i)
            add(i.toDouble() to if (chord == null) listOf(play.getInt(i)) else List(chord.length()) { chord.getInt(it) })
        }
    }
    val pitches = target.optJSONArray("midis")?.let { a -> List(a.length()) { a.getInt(it) } }
        ?: if (kind == "ear_melody_playback") sound.flatMap { it.second } else emptyList()
    val required = beats?.length() ?: pitches.size
    val answer = if (choices.isNotEmpty()) choices.first { it.getString("value") == target.getString("answer") }.getString("label")
        else beats?.let { a -> List(a.length()) { a.getDouble(it) }.joinToString(" · ") }
            ?: pitches.joinToString(" ") { CoursePerformance.name(it) }

    fun staff(): CourseScore? {
        if (kind != "staff_to_key") return null
        val clef = item.getString("clef")
        val note = JSONObject().put("midi", pitches.first()).put("beat", 0).put("dur", 4)
            .put("hand", if (clef == "bass") "L" else "R")
        return CourseScore(JSONObject().put("clef", clef).put("time_sig", "4/4").put("notes", JSONArray().put(note)))
    }

    fun correct(keys: List<Int>, times: List<Double>, choice: String): Boolean {
        if (choices.isNotEmpty()) return choice == target.getString("answer")
        if (beats != null) {
            if (times.isEmpty()) return false
            val remaining = times.map { (it - times.first()) * bpm / 60 }.toMutableList()
            val errors = sound.mapNotNull { (beat, _) ->
                val gap = remaining.minByOrNull { abs(it - beat) } ?: return@mapNotNull null
                if (abs(gap - beat) > .38) return@mapNotNull null
                remaining.remove(gap)
                abs(gap - beat)
            }
            return errors.isNotEmpty() && 75.0 * errors.size / required + 25 * (1-errors.average()/.38) -
                abs(times.size - required)*8 >= 75
        }
        if (kind == "chord_to_keys") return keys.toSet() == pitches.toSet()
        // 使用 LCS 对齐旋律回放，避免首音多按/漏按导致后续全部错位归零
        val m = pitches.size
        val n = keys.size
        val dp = Array(m + 1) { IntArray(n + 1) }
        for (i in m - 1 downTo 0) {
            for (j in n - 1 downTo 0) {
                dp[i][j] = if (pitches[i] == keys[j]) 1 + dp[i + 1][j + 1]
                else maxOf(dp[i + 1][j], dp[i][j + 1])
            }
        }
        val hits = dp[0][0]
        return hits >= required - 1 && hits * 100.0 / required - maxOf(0, keys.size - required) * 10 >= 75
    }

    fun mark(ok: Boolean, elapsed: Long, replays: Int): CourseMark {
        val fluency = if (kind.startsWith("ear_")) when {
            replays <= 1 -> 1.0
            replays == 2 -> .55
            else -> .25
        } else (1 - (elapsed - 3500) / 6500.0).coerceIn(.2, 1.0)
        return CourseMark(if (ok) round(700 + 300 * fluency) / 10 else 0.0,
            if (ok) tr("正确") else tr("正确答案") + " · " + answer)
    }
}
