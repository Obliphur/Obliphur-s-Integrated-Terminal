package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.ArrayDeque
import java.util.Random
import java.util.zip.ZipFile
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.*

/** SMF 0/1 读写、速度映射、人性化和差异统计；参考谱永远不做扰动。 */
object MusicMidi {
    data class Event(var tick: Long, var bytes: ByteArray)
    data class Score(val format: Int, val ppq: Int, val tracks: List<MutableList<Event>>)
    data class Note(val on: Double, val duration: Double, val pitch: Int, val velocity: Int, val track: Int)
    private fun u(b: Byte) = b.toInt() and 255

    fun read(data: ByteArray): Score {
        require(data.size in 14..Cfg.MUSIC_MAX_BYTES && String(data, 0, 4, Charsets.US_ASCII) == "MThd") { "MIDI 文件无效或格式不受支持" }
        var pos = 4
        fun number(n: Int): Int { require(pos + n <= data.size); var v = 0; repeat(n) { v = (v shl 8) or u(data[pos++]) }; return v }
        val header = number(4)
        val format = number(2); val count = number(2); val ppq = number(2)
        require(header >= 6 && header <= data.size - 8 && format in 0..1 && count > 0 && (format != 0 || count == 1) && ppq in 1..32767) { "MIDI 文件无效或格式不受支持" }
        pos = 8 + header
        var total = 0
        val tracks = (0 until count).map {
            require(pos + 8 <= data.size && String(data, pos, 4, Charsets.US_ASCII) == "MTrk")
            pos += 4
            val size = number(4); require(size >= 0 && size <= data.size - pos)
            val end = pos + size
            var tick = 0L; var running = 0
            fun vlq(): Int { var v = 0; repeat(4) { require(pos < end); val b = u(data[pos++]); v = (v shl 7) or (b and 127); if (b < 128) return v }; error("Invalid MIDI VLQ") }
            val events = ArrayList<Event>()
            while (pos < end) {
                require(++total <= Cfg.MUSIC_MAX_EVENTS)
                tick += vlq()
                require(pos < end)
                var status = u(data[pos])
                if (status >= 128) pos++ else { require(running != 0); status = running }
                val bytes: ByteArray
                if (status in 0x80..0xef) {
                    running = status
                    val length = if (status and 0xf0 in setOf(0xc0, 0xd0)) 1 else 2
                    require(pos + length <= end && (pos until pos + length).all { u(data[it]) < 128 })
                    bytes = byteArrayOf(status.toByte()) + data.copyOfRange(pos, pos + length); pos += length
                } else {
                    running = 0
                    require(status in setOf(0xff, 0xf0, 0xf7))
                    val start = pos
                    if (status == 0xff) { require(pos < end && u(data[pos]) < 128); pos++ }
                    val length = vlq(); require(length <= end - pos)
                    pos += length
                    bytes = byteArrayOf(status.toByte()) + data.copyOfRange(start, pos)
                    if (bytes.size > 1 && u(bytes[0]) == 255 && u(bytes[1]) == 81) require(bytes.size == 6 && bytes.drop(3).any { it != 0.toByte() })
                }
                events.add(Event(tick, bytes))
            }
            require(events.lastOrNull()?.bytes?.contentEquals(byteArrayOf(-1, 47, 0)) == true)
            events
        }
        require(pos == data.size)
        return Score(format, ppq, tracks)
    }

    private fun vlq(value: Long): ByteArray {
        require(value in 0..0x0fffffff)
        var v = value; val bytes = ArrayList<Byte>(); bytes.add((v and 127).toByte())
        while (v > 127) { v = v shr 7; bytes.add(((v and 127) or 128).toByte()) }
        return bytes.reversed().toByteArray()
    }
    fun write(score: Score): ByteArray {
        val out = ByteArrayOutputStream()
        fun number(v: Long, n: Int) { for (i in n - 1 downTo 0) out.write((v shr (i * 8)).toInt() and 255) }
        out.write("MThd".toByteArray()); number(6, 4); number(score.format.toLong(), 2); number(score.tracks.size.toLong(), 2); number(score.ppq.toLong(), 2)
        score.tracks.forEach { track ->
            val body = ByteArrayOutputStream(); var previous = 0L
            track.forEach { event -> body.write(vlq(event.tick - previous)); body.write(event.bytes); previous = event.tick }
            out.write("MTrk".toByteArray()); number(body.size().toLong(), 4); out.write(body.toByteArray())
        }
        return out.toByteArray()
    }

    class Tempo(score: Score) {
        private data class Point(val tick: Long, val sec: Double, val rate: Double)
        private val points: List<Point>
        init {
            val changes = sortedMapOf(0L to 500000)
            score.tracks.flatten().sortedBy { it.tick }.forEach { e -> if (e.bytes.size == 6 && u(e.bytes[0]) == 255 && u(e.bytes[1]) == 81)
                changes[e.tick] = (u(e.bytes[3]) shl 16) or (u(e.bytes[4]) shl 8) or u(e.bytes[5]) }
            var previous = 0L; var sec = 0.0; var rate = .5 / score.ppq
            points = changes.map { (tick, tempo) -> sec += (tick - previous) * rate; previous = tick; rate = tempo / 1000000.0 / score.ppq; Point(tick, sec, rate) }
        }
        fun seconds(tick: Long): Double { val p = points.last { it.tick <= tick }; return p.sec + (tick - p.tick) * p.rate }
        fun tick(seconds: Double): Long { val s = seconds.coerceAtLeast(0.0); val p = points.last { it.sec <= s }; return (p.tick + (s - p.sec) / p.rate).roundToLong().coerceAtLeast(0) }
    }
    private data class Pairing(val on: Event, val off: Event, val oldOn: Long, val oldOff: Long, val track: Int)
    private fun pairs(score: Score, drums: Boolean = true): List<Pairing> {
        val notes = ArrayList<Pairing>()
        score.tracks.forEachIndexed { index, track ->
            val active = HashMap<Int, ArrayDeque<Event>>()
            track.forEach { e ->
                val status = u(e.bytes[0]); val kind = status and 240
                if (kind in setOf(128, 144) && (drums || status and 15 != 9)) {
                    val key = (status and 15) * 128 + u(e.bytes[1]); val q = active.getOrPut(key) { ArrayDeque() }
                    if (kind == 144 && e.bytes[2] != 0.toByte()) q.add(e)
                    else if (q.isNotEmpty()) { val on = q.removeFirst(); notes.add(Pairing(on, e, on.tick, e.tick, index)) }
                }
            }
            require(active.values.all { it.isEmpty() }) { "MIDI 含有未结束的音符" }
        }
        return notes
    }
    fun notes(score: Score): List<Note> {
        val tempo = Tempo(score)
        return pairs(score).map { n -> Note(tempo.seconds(n.oldOn), tempo.seconds(n.oldOff) - tempo.seconds(n.oldOn), u(n.on.bytes[1]), u(n.on.bytes[2]), n.track) }.sortedBy { it.on }
    }
    fun duration(score: Score) = Tempo(score).seconds(score.tracks.maxOfOrNull { it.lastOrNull()?.tick ?: 0L } ?: 0L)

    fun humanize(bytes: ByteArray, seed: Long = System.nanoTime()): ByteArray {
        val score = read(bytes); val tempo = Tempo(score); val notes = pairs(score, drums = false)
        require(notes.isNotEmpty()) { "MIDI 没有可演奏的音符" }
        val rng = Random(seed); val knots = HashMap<Long, Double>()
        fun bounded(sigma: Double) = (rng.nextGaussian() * sigma).coerceIn(-Cfg.MUSIC_HUMANIZE_SIGMA_LIMIT * sigma, Cfg.MUSIC_HUMANIZE_SIGMA_LIMIT * sigma)
        val groups = notes.groupBy { it.oldOn }.toSortedMap(); val ticks = groups.keys.toList()
        ticks.forEachIndexed { index, tick ->
            val sec = tempo.seconds(tick)
            val gaps = listOf(index - 1, index + 1).filter { it in ticks.indices }.map { abs(tempo.seconds(ticks[it]) - sec) }
            val limit = (gaps.minOrNull() ?: Double.POSITIVE_INFINITY) * Cfg.MUSIC_HUMANIZE_IOI_FRACTION
            val position = tick / score.ppq.toDouble() / Cfg.MUSIC_HUMANIZE_DRIFT_BEATS
            val left = floor(position).toLong(); val f = position - left; val w = f * f * (3 - 2 * f)
            fun knot(i: Long) = knots.getOrPut(i) { (rng.nextDouble() * 2 - 1) * Cfg.MUSIC_HUMANIZE_DRIFT_MS / 1000 }
            val shared = knot(left) * (1 - w) + knot(left + 1) * w + bounded(Cfg.MUSIC_HUMANIZE_GROUP_MS) / 1000
            val velocity = bounded(Cfg.MUSIC_HUMANIZE_VELOCITY / 2)
            groups.getValue(tick).forEach { n ->
                val duration = tempo.seconds(n.oldOff) - sec
                val shift = (shared + bounded(Cfg.MUSIC_HUMANIZE_FINGER_MS) / 1000).coerceIn(-limit, limit)
                n.on.tick = tempo.tick(sec + shift)
                val release = (bounded(Cfg.MUSIC_HUMANIZE_RELEASE_MS) / 1000).coerceIn(-duration * Cfg.MUSIC_HUMANIZE_RELEASE_FRACTION, duration * Cfg.MUSIC_HUMANIZE_RELEASE_FRACTION)
                n.off.tick = max(n.on.tick + 1, tempo.tick(tempo.seconds(n.on.tick) + duration + release))
                n.on.bytes[2] = (u(n.on.bytes[2]) + velocity + bounded(Cfg.MUSIC_HUMANIZE_VELOCITY)).roundToInt().coerceIn(1, 127).toByte()
            }
        }
        notes.groupBy { (u(it.on.bytes[0]) and 15) * 128 + u(it.on.bytes[1]) }.values.forEach { seq ->
            val starts = seq.groupBy { it.oldOn }.toSortedMap()
            seq.forEach { n -> starts.entries.firstOrNull { it.key >= n.oldOff }?.let { next -> n.off.tick = min(n.off.tick, max(n.on.tick + 1, next.value.minOf { it.on.tick } - 1)) } }
        }
        score.tracks.forEach { track ->
            track.last().tick = track.maxOf { it.tick }
            fun priority(e: Event): Int {
                val status = u(e.bytes[0]); val kind = status and 240
                return when { e.bytes.contentEquals(byteArrayOf(-1, 47, 0)) -> 3; kind in setOf(128, 144) && status and 15 == 9 -> 1
                    kind == 128 || kind == 144 && e.bytes[2] == 0.toByte() -> 0; kind == 144 -> 2; else -> 1 }
            }
            track.sortWith(compareBy<Event> { it.tick }.thenBy { priority(it) })
        }
        return write(score)
    }

    fun compare(reference: ByteArray, performance: ByteArray): JSONObject {
        val rScore = read(reference); val pScore = read(performance)
        fun aligned(score: Score): List<Note> { val ns = notes(score); val start = ns.firstOrNull()?.on ?: 0.0; return ns.map { it.copy(on = it.on - start) } }
        val ref = aligned(rScore); val perf = aligned(pScore)
        require(ref.isNotEmpty() && perf.isNotEmpty()) { "MIDI 没有可演奏的音符" }
        val rd = ref.maxOf { it.on + it.duration }; val pd = perf.maxOf { it.on + it.duration }; val ratio = if (rd > 0 && pd > 0) pd / rd else 1.0
        val unused = perf.indices.toMutableSet(); val missing = ArrayList<Note>(); val matched = ArrayList<Pair<Note, Note>>()
        ref.forEach { r ->
            val i = unused.filter { perf[it].pitch == r.pitch }.minByOrNull { abs(perf[it].on / ratio - r.on) }
            if (i == null || abs(perf[i].on / ratio - r.on) > max(.75, rd * .01)) missing.add(r)
            else { unused.remove(i); matched.add(r to perf[i]) }
        }
        val onset = matched.map { (r, p) -> p.on / ratio - r.on }; val durations = matched.map { (r, p) -> p.duration / ratio - r.duration }
        return differenceSummary(matched.size, missing.map { it.pitch }, unused.sorted().map { perf[it].pitch },
            onset, durations, duration(pScore), ratio)
    }

    /** 文件复盘与课程实弹共用的差异摘要，时距与时值偏差以秒计。 */
    internal fun differenceSummary(hits: Int, missing: List<Int>, extras: List<Int>, onset: List<Double>,
                                   durations: List<Double>, length: Double, ratio: Double): JSONObject {
        fun mean(values: List<Double>, absolute: Boolean = false): Any = if (values.isEmpty()) JSONObject.NULL else (values.sumOf { if (absolute) abs(it) else it } / values.size * 1000).roundToLong()
        fun counts(ns: List<Int>) = JSONObject().apply { ns.groupingBy { it }.eachCount().forEach { (pitch, n) -> put(pitch.toString(), n) } }
        return JSONObject().put("schema", 1).put("summary", JSONObject().put("reference_notes", hits + missing.size).put("performance_notes", hits + extras.size)
            .put("matched", hits).put("missing", missing.size).put("extra", extras.size).put("performance_duration_ms", (length * 1000).roundToLong())
            .put("tempo_ratio_percent", (ratio * 100).roundToLong()).put("onset_error_ms_mean", mean(onset)).put("onset_error_ms_abs_mean", mean(onset, true))
            .put("duration_error_ms_abs_mean", mean(durations, true)))
            .put("largest_timing_errors_ms", JSONArray(onset.map { (it * 1000).roundToLong() }.sortedByDescending { abs(it) }.take(8)))
            .put("missing_pitch_counts", counts(missing)).put("extra_pitch_counts", counts(extras))
    }

    /** 实时输入和转录共用秒→固定速度 MIDI，保留控制器和尾部时长。 */
    fun recording(events: List<Pair<Double, ByteArray>>, duration: Double): ByteArray {
        val track = events.map { (sec, bytes) -> Event((sec * 960).roundToLong().coerceAtLeast(0), bytes) }.toMutableList()
        track.add(Event((duration * 960).roundToLong().coerceAtLeast(track.maxOfOrNull { it.tick } ?: 0), byteArrayOf(-1, 47, 0)))
        track.sortBy { it.tick }
        return write(Score(0, 480, listOf(track)))
    }

    private val NOTE_NAMES = arrayOf("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
    private val STEP_TO_PC = mapOf("C" to 0, "D" to 2, "E" to 4, "F" to 5, "G" to 7, "A" to 9, "B" to 11)
    private val MAJOR_KEYS = mapOf(
        -7 to "Cb major", -6 to "Gb major", -5 to "Db major", -4 to "Ab major", -3 to "Eb major", -2 to "Bb major", -1 to "F major",
        0 to "C major", 1 to "G major", 2 to "D major", 3 to "A major", 4 to "E major", 5 to "B major", 6 to "F# major", 7 to "C# major",
    )
    private val MINOR_KEYS = mapOf(
        -7 to "Ab minor", -6 to "Eb minor", -5 to "Bb minor", -4 to "F minor", -3 to "C minor", -2 to "G minor", -1 to "D minor",
        0 to "A minor", 1 to "E minor", 2 to "B minor", 3 to "F# minor", 4 to "C# minor", 5 to "G# minor", 6 to "D# minor", 7 to "A# minor",
    )
    private fun midiName(pitch: Int): String {
        val p = pitch.coerceIn(0, 127)
        return "${NOTE_NAMES[p % 12]}${p / 12 - 1}"
    }
    private fun fmtTime(sec: Double): String {
        val s = sec.roundToInt().coerceAtLeast(0)
        return "${s / 60}:%02d".format(s % 60)
    }
    private fun keyLabel(fifths: Int, mode: String = ""): String {
        val f = fifths.coerceIn(-7, 7)
        return when (mode.trim().lowercase()) {
            "minor" -> MINOR_KEYS[f] ?: "A minor"
            "major" -> MAJOR_KEYS[f] ?: "C major"
            else -> if (f == 0) "C major / A minor (0)" else "${MAJOR_KEYS[f]} / ${MINOR_KEYS[f]}"
        }
    }

    /** 单份原谱/MIDI 解析，用于「乐曲分析 → 原曲解析」。 */
    fun analyzeScoreFile(file: File): JSONObject {
        require(file.isFile && file.length() in 1..Cfg.MUSIC_MAX_BYTES.toLong()) { "音乐文件不存在或超过50 MiB" }
        val ext = file.extension.lowercase()
        val hint = file.nameWithoutExtension.replace('_', ' ').trim()
        return when (ext) {
            "mid", "midi" -> analyzeMidi(file.readBytes(), hint)
            "musicxml", "xml" -> analyzeMusicXml(file.readBytes(), hint)
            "mxl" -> {
                val xml = ZipFile(file).use { z ->
                    val container = z.getEntry("META-INF/container.xml")?.let { z.getInputStream(it).use { s -> s.readBytes().toString(Charsets.UTF_8) } }
                    val root = container?.let { Regex("full-path\\s*=\\s*[\"']([^\"']+)[\"']").find(it)?.groupValues?.get(1) }
                    val entry = root?.let(z::getEntry) ?: z.entries().asSequence().firstOrNull { !it.isDirectory && !it.name.startsWith("META-INF/") && it.name.endsWith(".xml", true) }
                        ?: error("压缩包中没有可读取的乐谱")
                    require(entry.size in 1..Cfg.MUSIC_MAX_BYTES.toLong()) { "乐谱解压后过大" }
                    z.getInputStream(entry).use { it.readBytes() }
                }
                analyzeMusicXml(xml, hint)
            }
            else -> throw IllegalArgumentException("安卓原曲解析支持 MIDI、MusicXML 或 MXL 乐谱")
        }
    }

    fun analyzeMidi(bytes: ByteArray, titleHint: String = ""): JSONObject {
        val score = read(bytes)
        val tempo = Tempo(score)
        val ns = notes(score)
        require(ns.isNotEmpty()) { "MIDI 没有可解析的音符" }
        val dur = max(duration(score), ns.maxOf { it.on + it.duration })
        val tempos = sortedMapOf(0L to 500000)
        val timeSigs = sortedMapOf(0L to (4 to 4))
        val keys = ArrayList<Pair<Long, String>>()
        val trackNames = ArrayList<String>()
        var susPresses = 0
        var maxTick = 0L
        score.tracks.forEach { track ->
            track.forEach { e ->
                if (e.tick > maxTick) maxTick = e.tick
                if (e.bytes.size >= 2 && u(e.bytes[0]) == 0xff) {
                    val mtype = u(e.bytes[1])
                    if (mtype == 0x51 && e.bytes.size == 6) {
                        val us = (u(e.bytes[3]) shl 16) or (u(e.bytes[4]) shl 8) or u(e.bytes[5])
                        if (us > 0) tempos[e.tick] = us
                    } else if (mtype == 0x58 && e.bytes.size >= 5) {
                        timeSigs[e.tick] = u(e.bytes[3]).coerceAtLeast(1) to (1 shl u(e.bytes[4]).coerceAtMost(6))
                    } else if (mtype == 0x59 && e.bytes.size >= 5) {
                        val sf = e.bytes[3].toInt()
                        val mi = u(e.bytes[4])
                        keys.add(e.tick to keyLabel(sf, if (mi == 1) "minor" else "major"))
                    } else if (mtype == 0x03 && e.bytes.size > 3 && trackNames.size < 8) {
                        val name = String(e.bytes, 3, e.bytes.size - 3, Charsets.UTF_8).trim().take(60)
                        if (name.isNotEmpty()) trackNames.add(name)
                    }
                } else if (e.bytes.size == 3 && (u(e.bytes[0]) and 0xf0) == 0xb0 && u(e.bytes[1]) == 64 && u(e.bytes[2]) >= 64) {
                    susPresses++
                }
            }
        }
        val measureStarts = ArrayList<Long>().apply { add(0L) }
        val tsEntries = timeSigs.entries.toList()
        var mTick = 0L; var tsIdx = 0
        while (mTick < maxTick && measureStarts.size < 4000) {
            while (tsIdx + 1 < tsEntries.size && tsEntries[tsIdx + 1].key <= mTick) tsIdx++
            val (num, den) = tsEntries[tsIdx].value
            mTick += (score.ppq * 4L * num / den).coerceAtLeast(1L)
            measureStarts.add(mTick)
        }
        fun tickToMeasure(tk: Long): Int {
            var idx = measureStarts.binarySearch(tk)
            if (idx < 0) idx = -idx - 2
            return (idx + 1).coerceAtLeast(1)
        }
        val measureCount = tickToMeasure(tempo.tick(ns.last().on)).coerceAtLeast(1)
        val bpms = tempos.values.map { (60_000_000.0 / it * 10.0).roundToInt() / 10.0 }
        val vels = ns.map { it.velocity }
        val velMean = vels.average()
        val sections = JSONArray()
        val targetSections = min(10, max(1, (measureCount + 7) / 8))
        val chunk = max(4, (measureCount + targetSections - 1) / targetSections)
        var startM = 1
        while (startM <= measureCount) {
            val endM = min(measureCount, startM + chunk - 1)
            val sTime = tempo.seconds(measureStarts[(startM - 1).coerceAtMost(measureStarts.lastIndex)])
            val eTime = if (endM < measureStarts.size) tempo.seconds(measureStarts[endM]) else dur
            val sn = ns.filter { it.on >= sTime - 1e-4 && it.on < eTime + 1e-4 }
            if (sn.isNotEmpty()) {
                var chordMax = 1; var curChord = 1; var prevOn = sn.first().on
                sn.drop(1).forEach { n ->
                    if (n.on - prevOn <= 0.04) { curChord++; if (curChord > chordMax) chordMax = curChord }
                    else { curChord = 1; prevOn = n.on }
                }
                val sp = sn.map { it.pitch }; val sv = sn.map { it.velocity }
                val nps = (sn.size / max(0.5, eTime - sTime) * 10.0).roundToInt() / 10.0
                sections.put(JSONObject()
                    .put("measures", if (startM == endM) "$startM" else "$startM-$endM")
                    .put("time", "${fmtTime(sTime)}-${fmtTime(eTime)}")
                    .put("velocity_mean", sv.average().roundToInt())
                    .put("velocity_range", "${sv.min()}-${sv.max()}")
                    .put("pitch_range", "${midiName(sp.min())}-${midiName(sp.max())}")
                    .put("notes_per_sec", nps)
                    .put("max_chord_size", chordMax))
            }
            startM += chunk
        }
        val keyArr = JSONArray()
        keys.forEach { (tk, k) -> keyArr.put(JSONObject().put("measure", tickToMeasure(tk)).put("key", k)) }
        val tsArr = JSONArray()
        tsEntries.forEach { (tk, pair) -> tsArr.put(JSONObject().put("measure", tickToMeasure(tk)).put("meter", "${pair.first}/${pair.second}")) }
        return JSONObject()
            .put("schema", 1).put("mode", "score_analysis").put("source_format", "midi")
            .put("title", titleHint.ifBlank { "未命名 MIDI" })
            .put("track_names", JSONArray(trackNames))
            .put("summary", JSONObject()
                .put("duration_sec", (dur * 10.0).roundToInt() / 10.0)
                .put("duration_text", fmtTime(dur))
                .put("measure_count", measureCount)
                .put("total_notes", ns.size)
                .put("pitch_range", JSONObject().put("low", midiName(ns.minOf { it.pitch })).put("high", midiName(ns.maxOf { it.pitch })))
                .put("keys", keyArr)
                .put("time_signatures", tsArr)
                .put("tempo_profile", JSONObject().put("initial_bpm", bpms.first()).put("min_bpm", bpms.min()).put("max_bpm", bpms.max()))
                .put("dynamics_profile", JSONObject().put("velocity_min", vels.min()).put("velocity_max", vels.max()).put("velocity_mean", (velMean * 10.0).roundToInt() / 10.0))
                .put("pedal_usage", JSONObject().put("sustain_presses", susPresses)))
            .put("sections", sections)
    }

    fun analyzeMusicXml(xmlBytes: ByteArray, titleHint: String = ""): JSONObject {
        val factory = DocumentBuilderFactory.newInstance().apply {
            isNamespaceAware = false
            try { setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) } catch (_: Exception) {}
        }
        val doc = factory.newDocumentBuilder().parse(ByteArrayInputStream(xmlBytes))
        fun firstText(tag: String): String {
            val list = doc.getElementsByTagName(tag)
            for (i in 0 until list.length) {
                val t = list.item(i)?.textContent?.trim().orEmpty()
                if (t.isNotEmpty()) return t
            }
            return ""
        }
        val title = firstText("work-title").ifEmpty { firstText("movement-title") }.ifEmpty { titleHint }.ifEmpty { "未命名乐谱" }
        val composer = firstText("creator")
        val keys = JSONArray(); val timeSigs = JSONArray(); val tempos = JSONArray()
        val dynSet = LinkedHashSet<String>(); val exprSet = LinkedHashSet<String>()
        val pitches = ArrayList<Int>()
        var pedalEvents = 0; var slurCount = 0; var measureCount = 0
        val parts = doc.getElementsByTagName("part")
        val measureNotes = HashMap<Int, ArrayList<Int>>()
        val measureDyns = HashMap<Int, ArrayList<String>>()
        val measureExprs = HashMap<Int, ArrayList<String>>()
        for (pi in 0 until parts.length) {
            val part = parts.item(pi) as? org.w3c.dom.Element ?: continue
            val children = part.childNodes
            var mPos = 0
            for (ci in 0 until children.length) {
                val mEl = children.item(ci) as? org.w3c.dom.Element ?: continue
                if (mEl.tagName != "measure") continue
                mPos++
                val mNum = mEl.getAttribute("number").toIntOrNull()?.takeIf { it > 0 } ?: mPos
                if (mNum > measureCount) measureCount = mNum
                val nodes = mEl.childNodes
                for (ni in 0 until nodes.length) {
                    val ch = nodes.item(ni) as? org.w3c.dom.Element ?: continue
                    when (ch.tagName) {
                        "attributes" -> {
                            val kNodes = ch.getElementsByTagName("key")
                            if (pi == 0 && kNodes.length > 0) {
                                val kel = kNodes.item(0) as org.w3c.dom.Element
                                val f = kel.getElementsByTagName("fifths").item(0)?.textContent?.trim()?.toIntOrNull()
                                val md = kel.getElementsByTagName("mode").item(0)?.textContent?.trim().orEmpty()
                                if (f != null) keys.put(JSONObject().put("measure", mNum).put("key", keyLabel(f, md)))
                            }
                            val tNodes = ch.getElementsByTagName("time")
                            if (pi == 0 && tNodes.length > 0) {
                                val tel = tNodes.item(0) as org.w3c.dom.Element
                                val b = tel.getElementsByTagName("beats").item(0)?.textContent?.trim().orEmpty()
                                val bt = tel.getElementsByTagName("beat-type").item(0)?.textContent?.trim().orEmpty()
                                if (b.isNotEmpty() && bt.isNotEmpty()) timeSigs.put(JSONObject().put("measure", mNum).put("meter", "$b/$bt"))
                            }
                        }
                        "direction" -> {
                            val wList = ch.getElementsByTagName("words")
                            for (wi in 0 until wList.length) {
                                val w = wList.item(wi)?.textContent?.trim()?.replace(Regex("\\s+"), " ").orEmpty().take(60)
                                if (w.isNotEmpty()) {
                                    if (exprSet.size < 20) exprSet.add(w)
                                    measureExprs.getOrPut(mNum) { ArrayList() }.add(w)
                                }
                            }
                            val sList = ch.getElementsByTagName("sound")
                            for (si in 0 until sList.length) {
                                val bpm = (sList.item(si) as? org.w3c.dom.Element)?.getAttribute("tempo")?.toDoubleOrNull()
                                if (bpm != null && tempos.length() < 16) tempos.put(JSONObject().put("measure", mNum).put("bpm", (bpm * 10.0).roundToInt() / 10.0))
                            }
                            val dList = ch.getElementsByTagName("dynamics")
                            for (di in 0 until dList.length) {
                                val dn = dList.item(di).childNodes
                                for (k in 0 until dn.length) {
                                    val tag = (dn.item(k) as? org.w3c.dom.Element)?.tagName.orEmpty()
                                    if (tag.isNotEmpty() && tag != "other-dynamics") {
                                        dynSet.add(tag)
                                        measureDyns.getOrPut(mNum) { ArrayList() }.add(tag)
                                    }
                                }
                            }
                            val pList = ch.getElementsByTagName("pedal")
                            pedalEvents += pList.length
                        }
                        "note" -> {
                            if (ch.getElementsByTagName("rest").length > 0) continue
                            val pEl = ch.getElementsByTagName("pitch").item(0) as? org.w3c.dom.Element ?: continue
                            val step = pEl.getElementsByTagName("step").item(0)?.textContent?.trim()?.uppercase().orEmpty()
                            val oct = pEl.getElementsByTagName("octave").item(0)?.textContent?.trim()?.toIntOrNull() ?: 4
                            val alt = pEl.getElementsByTagName("alter").item(0)?.textContent?.trim()?.toDoubleOrNull() ?: 0.0
                            val pc = STEP_TO_PC[step] ?: continue
                            val midi = ((oct + 1) * 12 + pc + alt).roundToInt()
                            pitches.add(midi)
                            measureNotes.getOrPut(mNum) { ArrayList() }.add(midi)
                            val sl = ch.getElementsByTagName("slur")
                            for (si in 0 until sl.length) {
                                if ((sl.item(si) as? org.w3c.dom.Element)?.getAttribute("type") == "start") slurCount++
                            }
                        }
                    }
                }
            }
        }
        require(pitches.isNotEmpty()) { "乐谱中没有可解析的音符" }
        val mc = measureCount.coerceAtLeast(1)
        val sections = JSONArray()
        val targetSections = min(10, max(1, (mc + 7) / 8))
        val chunk = max(4, (mc + targetSections - 1) / targetSections)
        var s = 1
        while (s <= mc) {
            val e = min(mc, s + chunk - 1)
            val sp = (s..e).flatMap { measureNotes[it].orEmpty() }
            val sd = (s..e).flatMap { measureDyns[it].orEmpty() }.distinct().take(8)
            val se = (s..e).flatMap { measureExprs[it].orEmpty() }.distinct().take(6)
            val obj = JSONObject()
                .put("measures", if (s == e) "$s" else "$s-$e")
                .put("notes_per_measure", (sp.size.toDouble() / (e - s + 1) * 10.0).roundToInt() / 10.0)
            if (sp.isNotEmpty()) obj.put("pitch_range", "${midiName(sp.min())}-${midiName(sp.max())}")
            if (sd.isNotEmpty()) obj.put("dynamics", JSONArray(sd))
            if (se.isNotEmpty()) obj.put("expressions", JSONArray(se))
            sections.put(obj)
            s += chunk
        }
        return JSONObject()
            .put("schema", 1).put("mode", "score_analysis").put("source_format", "musicxml")
            .put("title", title).put("composer", composer)
            .put("summary", JSONObject()
                .put("measure_count", mc).put("total_notes", pitches.size)
                .put("pitch_range", JSONObject().put("low", midiName(pitches.min())).put("high", midiName(pitches.max())))
                .put("keys", keys).put("time_signatures", timeSigs).put("tempos", tempos)
                .put("dynamics_used", JSONArray(dynSet.toList()))
                .put("expression_terms", JSONArray(exprSet.toList()))
                .put("pedal_events", pedalEvents).put("slur_count", slurCount))
            .put("sections", sections)
    }
}
