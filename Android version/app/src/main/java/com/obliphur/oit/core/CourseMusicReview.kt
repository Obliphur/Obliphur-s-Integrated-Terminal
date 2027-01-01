package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.roundToInt

/** 只在本遍结果界面持有；不进入成绩、存档或聊天。 */
internal class CourseMusicReview(private val piece: JSONObject, private val take: List<MusicMidi.Note>,
                                private val bpm: Double, private val mode: String = "score") {
    companion object {
        fun rhythm(beats: List<Double>, times: List<Double>, bpm: Double, meter: String? = null): CourseMusicReview {
            val notes = beats.map { JSONObject().put("beat", it).put("midi", 60) }
            val taps = times.map { MusicMidi.Note(it, 0.0, 60, 0, 0) }
            return CourseMusicReview(JSONObject().put("notes", JSONArray(notes)).put("time_sig", meter), taps, bpm, "rhythm")
        }

        fun drill(item: TheoryItem, keys: List<Int>, times: List<Double>): CourseMusicReview? {
            if (keys.isEmpty() || item.choices.isNotEmpty()) return null
            if (item.kind == "ear_rhythm_tap") return rhythm(item.sound.map { it.first }, times, item.bpm.toDouble())
            val notes = item.pitches.mapIndexed { i, pitch ->
                JSONObject().put("beat", if (item.kind == "chord_to_keys") 0 else i).put("midi", pitch)
            }
            val played = keys.mapIndexed { i, pitch -> MusicMidi.Note(times.getOrElse(i) { 0.0 }, 0.0, pitch, 0, 0) }
            return CourseMusicReview(JSONObject().put("notes", JSONArray(notes)), played, item.bpm.toDouble(), "pitch")
        }
    }

    private class Row(val pos: Int) {
        var count = 0
        val missed = JSONArray()
        var gap: Int? = null
        var hold: Int? = null
        fun json() = JSONArray().put(pos).put(count).put(missed).put(gap ?: JSONObject.NULL).put(hold ?: JSONObject.NULL)
    }

    fun data(): JSONObject {
        val notes = piece.getJSONArray("notes").objects().sortedWith(compareBy({ it.getDouble("beat") }, { it.getInt("midi") }))
        val played = take.sortedWith(compareBy({ it.on }, { it.pitch }))
        require(notes.isNotEmpty() && played.isNotEmpty()) { tr("缺少参考谱或未录到有效演奏。") }
        val pairs = if (mode == "rhythm") (0 until minOf(notes.size, played.size)).associateWith { it }
            else CoursePerformance.match(notes, played)
        val samples = if (mode != "score") emptyList() else pairs.entries.zipWithNext { a, b ->
            val beats = notes[b.key].getDouble("beat") - notes[a.key].getDouble("beat")
            val elapsed = played[b.value].on - played[a.value].on
            if (beats > 0.1 && elapsed > 0) elapsed / beats else null
        }.filterNotNull().sorted()
        val step = if (samples.isEmpty()) 60.0 / bpm else (samples[samples.size / 2] + samples[(samples.size - 1) / 2]) / 2
        val hasBars = mode == "score" || piece.optString("time_sig").isNotBlank()
        val meter = CoursePerformance.measureLength(piece)
        val rows = linkedMapOf<Int, Row>()
        val missing = mutableListOf<Int>()
        val gaps = mutableListOf<Double>()
        val holds = mutableListOf<Double>()
        var previous: Pair<Double, Double>? = null
        notes.forEachIndexed { i, n ->
            val beat = n.getDouble("beat")
            val pos = if (hasBars) CoursePerformance.measureNumber(piece, n, meter) else i + 1
            val row = rows.getOrPut(pos) { Row(pos) }
            row.count++
            val j = pairs[i]
            if (j == null) {
                missing.add(n.getInt("midi"))
                if (row.missed.length() < 4) row.missed.put(if (mode == "rhythm") JSONObject.NULL else n.getInt("midi"))
            } else if (mode != "pitch") {
                val p = played[j]
                previous?.let { (b, t) ->
                    val gap = p.on - t - (beat - b) * step
                    gaps.add(gap)
                    if (row.gap == null || abs(gap * 1000) > abs(row.gap ?: 0)) row.gap = (gap * 1000).roundToInt()
                }
                previous = beat to p.on
                if (mode == "score" && p.duration > 0) {
                    val delta = p.duration - n.getDouble("dur") * step
                    holds.add(delta)
                    if (row.hold == null || abs(delta * 1000) > abs(row.hold ?: 0)) row.hold = (delta * 1000).roundToInt()
                }
            }
        }
        val used = pairs.values.toSet()
        val extra = played.indices.filterNot { it in used }.map { played[it].pitch }
        val length = played.maxOf { it.on + it.duration } - played.first().on
        val result = MusicMidi.differenceSummary(pairs.size, missing, extra, gaps, holds, length, step * bpm / 60)
        if (samples.isEmpty()) result.getJSONObject("summary").remove("tempo_ratio_percent")
        if (mode == "rhythm") {
            result.remove("missing_pitch_counts")
            result.remove("extra_pitch_counts")
        }
        if (mode == "pitch") result.getJSONObject("summary").remove("performance_duration_ms")
        else result.put("练习BPM", bpm)
        val selected = if (rows.size <= 64) rows.values else {
            val middle = rows.values.drop(1).dropLast(1).sortedWith(compareByDescending<Row> { it.missed.length() }
                .thenByDescending { abs(it.gap ?: 0) }.thenByDescending { abs(it.hold ?: 0) }).take(62)
            listOf(rows.values.first()) + middle.sortedBy { it.pos } + rows.values.last()
        }
        return result.put("练习", piece.optString("title").take(80))
            .put("类型", when (mode) { "score" -> "实弹"; "rhythm" -> "节奏"; else -> "仅音高" })
            .put("位置", when { hasBars -> "小节"; mode == "rhythm" -> "敲击序号"; else -> "音序" })
            .put("位置明细", JSONArray(selected.map { it.json() }))
    }

    fun prompt() = "请直接向练习者指出本遍的优点、最值得改进的问题和具体练法，依据数据举例，勿复述分数。" +
        "有谱时明确指出第几小节；无谱时按从1开始的音序或敲击序号定位，不得编造小节。" +
        "每行[位置,应弹数,漏音MIDI(最多4个),最大相邻起音间隔偏差ms,最大按键时值偏差ms]。" +
        "正为晚/长，负为早/短，null为未知。速度比为实弹每拍用时/练习每拍用时。" +
        "节奏题忽略音高，仅音高题不评时间；没有证据的方面不要猜测。\n" + data()
}
