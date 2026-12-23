package com.obliphur.oit.core

import org.json.JSONObject
import kotlin.math.ceil

/** 以四分音符为一拍，双手共用时间轴。 */
internal class CourseScore(piece: JSONObject) {
    data class Tone(val pitch: Int, val beat: Double, val length: Double, val bass: Boolean, val finger: Int)
    val meter = piece.getString("time_sig").substringBefore('/').toInt()
    val clef = piece.getString("clef")
    val tones = piece.getJSONArray("notes").objects().map {
        Tone(it.getInt("midi"), it.getDouble("beat"), it.getDouble("dur"),
            it.optString("hand") == "L", it.optInt("finger"))
    }.sortedBy { it.beat }
    val end = if (tones.isEmpty()) 0.0 else tones.maxOf { it.beat + it.length }
    val measures = ceil(end / meter).toInt()
    val groups = tones.groupBy { it.beat }.values.toList()
    val keys = if (tones.isEmpty()) emptyList() else
        (tones.minOf { it.pitch } - 1..tones.maxOf { it.pitch } + 1).filterNot { black(it) }
    fun black(pitch: Int) = pitch % 12 in listOf(1, 3, 6, 8, 10)

    /** 同拍和弦允许任意按键顺序，漏音后在附近几个拍位重新定位。 */
    class Follower(private val score: CourseScore) {
        private var index = 0
        private val matched = mutableSetOf<Int>()
        var beat = -1.0
            private set
        fun press(pitch: Int) {
            val groups = score.groups
            val found = (index until minOf(index + 4, groups.size)).firstOrNull { i ->
                (i != index || pitch !in matched) && groups[i].any { it.pitch == pitch }
            } ?: return
            if (found != index) matched.clear()
            index = found
            val chord = groups[index]
            beat = chord.first().beat
            matched.add(pitch)
            if (chord.all { it.pitch in matched }) {
                index++
                matched.clear()
            }
        }
    }
}
