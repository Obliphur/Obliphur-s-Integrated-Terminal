package com.obliphur.oit.ui

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.pm.ActivityInfo
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.*
import com.obliphur.oit.ai.Ai
import kotlinx.coroutines.*
import org.json.JSONObject

private fun MusicMidiInput.Port.id() = "${device.id}/$number"

@Composable
internal fun PerformanceReview(take: CourseMusicReview) = key(take) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var text by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    if (text.isNotBlank()) {
        Heading(tr("演奏评判"))
        CourseReading(text)
    } else {
        PlainButton(tr(if (busy) "评判中…" else "演奏评判"), enabled = !busy) {
            if (!busy) {
                busy = true
                error = ""
                scope.launch {
                    try {
                        text = withContext(Dispatchers.IO) {
                            val comm = OitApp.instance.core.comm
                            val cfg = comm.aiConfig()
                            val profile = cfg.taskProfile("review", cfg.configFor(comm.personaName()))
                            Ai.subagent(profile.copy(module = "course"), "music_review", take.prompt()).trim().ifBlank {
                                error(tr("模型未返回评判，请重试。"))
                            }
                        }
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        error = e.message ?: tr("演奏评判失败，请重试。")
                    } finally { busy = false }
                }
            }
        }
        if (error.isNotBlank()) Dim(error, color = LocalOit.current.danger)
    }
}

@Composable
internal fun MidiExercise(input: MusicMidiInput, piece: JSONObject, busy: Boolean, error: String, graded: Boolean, formal: Boolean, leave: () -> Unit,
                          onMark: (CourseMark, CourseMusicReview?) -> Unit) {
    var open by remember { mutableStateOf(!graded) }
    if (!open) {
        AccentButton(tr("进入练琴"), !busy, Modifier.fillMaxWidth()) { open = true }
        return
    }
    Dialog(onDismissRequest = { if (!busy && !input.recording) open = false },
        properties = DialogProperties(usePlatformDefaultWidth = false, dismissOnClickOutside = false)) {
        val window = (LocalView.current.parent as? DialogWindowProvider)?.window
        DisposableEffect(window) {
            window?.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            onDispose { window?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
        }
        PianoRoom(input, piece, busy, error, formal, leave) { mark, take ->
            open = false
            onMark(mark, take)
        }
    }
}

@Composable
private fun PianoRoom(input: MusicMidiInput, piece: JSONObject, busy: Boolean, error: String, formal: Boolean, leave: () -> Unit,
                      onMark: (CourseMark, CourseMusicReview?) -> Unit) {
    val o = LocalOit.current
    val theory = remember(piece) { if (piece.has("target")) TheoryItem(piece) else null }
    val score = remember(piece) { if (theory == null) CourseScore(piece) else null }
    val notation = remember(piece) { if (score == null) "" else CoursePerformance.notation(piece) }
    val piano = remember { CoursePiano() }
    val prefs = remember { OitApp.instance.getSharedPreferences("course_piano", Context.MODE_PRIVATE) }
    var ports by remember { mutableStateOf(input.ports()) }
    var selected by remember {
        val last = prefs.getString("port", null)
        mutableStateOf(when (last) {
            null -> ports.firstOrNull()?.id().orEmpty()
            else -> ports.firstOrNull { it.id() == last }?.id().orEmpty()
        })
    }
    var scan by remember { mutableStateOf(false) }
    var options by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("") }
    var connected by remember { mutableStateOf(false) }
    var recording by remember { mutableStateOf(false) }
    var countdown by remember { mutableIntStateOf(0) }
    var demo by remember { mutableStateOf(false) }
    var metro by remember { mutableStateOf(false) }
    var speed by remember { mutableIntStateOf(100) }
    var prep by remember { mutableIntStateOf(prefs.getInt("delay", -1)) }
    var auto by remember { mutableStateOf(prefs.getBoolean("follow", true)) }
    var count by remember { mutableIntStateOf(0) }
    var held by remember { mutableStateOf(emptySet<Int>()) }
    var beat by remember { mutableDoubleStateOf(-1.0) }
    var follower by remember { mutableStateOf(score?.let { CourseScore.Follower(it) }) }
    val width = LocalConfiguration.current.screenWidthDp
    val bars = if (score == null) 1 else minOf(score.measures, ((width - 80) / (score.meter * 46)).coerceIn(1, 4))
    var first by remember { mutableIntStateOf(0) }
    val bpm = (piece.optInt("target_bpm", 60) * speed / 100).coerceAtLeast(20)
    val locked = recording || countdown > 0 || demo || busy
    val virtual = selected.isEmpty()
    var session by remember { mutableIntStateOf(0) }
    var foreground by remember { mutableStateOf(true) }

    fun reset() {
        input.resetTake()
        count = 0
        follower = score?.let { CourseScore.Follower(it) }
        first = 0
        beat = -1.0
        held = emptySet()
        piano.silence()
    }
    fun cancel() {
        countdown = 0
        demo = false
        recording = false
        reset()
    }
    fun selectPort(id: String) {
        scan = false
        input.stopBluetoothScan()
        selected = id
        prefs.edit().putString("port", id).apply()
        session++
        message = ""
        options = false
    }
    fun startScan() {
        scan = runCatching { input.scanBluetooth() }.getOrDefault(false)
        message = if (scan) tr("正在搜索蓝牙 MIDI 设备") else tr("无法搜索蓝牙 MIDI 设备")
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        if (it.values.all { allowed -> allowed }) startScan() else message = tr("蓝牙权限未授予")
    }
    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_STOP) {
                foreground = false
                cancel()
                metro = false
                scan = false
                input.stopBluetoothScan()
                input.cancel()
            } else if (event == Lifecycle.Event.ON_START) foreground = true
        }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer); input.stopBluetoothScan(); input.cancel(); piano.silence() }
    }
    LaunchedEffect(scan) {
        if (scan) {
            delay(12000)
            input.stopBluetoothScan()
            scan = false
            message = if (input.error.isNotEmpty()) tr(input.error) else if (ports.isEmpty()) tr("未连接 MIDI 设备") else ""
        }
    }
    LaunchedEffect(foreground) {
        while (foreground) {
            ports = input.ports()
            if (scan && input.error.isNotEmpty()) message = tr(input.error)
            if (selected.isNotEmpty() && ports.none { it.id() == selected }) {
                cancel()
                selected = ""
                message = tr("MIDI 连接已断开")
            }
            delay(600)
        }
    }
    LaunchedEffect(selected, session, foreground, busy) {
        connected = false
        input.cancel()
        if (!foreground || busy) return@LaunchedEffect
        reset()
        try {
            if (virtual) input.startVirtual()
            else {
                val port = ports.firstOrNull { it.id() == selected }
                if (port == null) {
                    message = tr("未找到已选 MIDI 设备，请重新连接")
                    connected = false
                    cancel()
                    return@LaunchedEffect
                }
                input.start(port)
            }
            val start = SystemClock.elapsedRealtime()
            while (input.recording) {
                connected = input.connected
                if (!connected && SystemClock.elapsedRealtime() - start > 10000) {
                    input.cancel()
                    break
                }
                if (!demo && countdown == 0) {
                    held = input.keys()
                    val attacks = if (score == null) emptyList() else input.attacksSince(count)
                    if (attacks.isNotEmpty()) {
                        attacks.forEach { follower?.press(it) }
                        count += attacks.size
                        beat = follower?.beat ?: -1.0
                    }
                }
                delay(32)
            }
            if (input.error.isNotEmpty() || !connected) {
                message = tr(input.error.ifEmpty { "无法打开 MIDI 设备" })
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            message = e.message ?: tr("无法打开 MIDI 设备")
        }
        connected = false
        cancel()
    }
    LaunchedEffect(beat, auto, bars) {
        if (score == null) return@LaunchedEffect
        val bar = (beat / score.meter).toInt()
        if (auto && beat >= 0 && bar !in first until first + bars)
            first = minOf(bar, score.measures - bars)
        first = first.coerceAtMost(score.measures - bars)
    }
    LaunchedEffect(countdown) {
        if (countdown > 0) {
            delay(1000)
            countdown--
            if (countdown == 0 && connected) {
                reset()
                recording = true
            }
        }
    }
    LaunchedEffect(metro, bpm, recording, demo) {
        if (!metro || score == null) return@LaunchedEffect
        val tick = runCatching { ToneGenerator(AudioManager.STREAM_MUSIC, 45) }.getOrNull() ?: return@LaunchedEffect
        val start = SystemClock.elapsedRealtime()
        var i = 0L
        try {
            while (isActive) {
                tick.startTone(if (i % score.meter == 0L) ToneGenerator.TONE_PROP_ACK else ToneGenerator.TONE_PROP_BEEP, 55)
                delay(start + ++i * 60000 / bpm - SystemClock.elapsedRealtime())
            }
        } finally { tick.release() }
    }
    LaunchedEffect(foreground, virtual || demo || theory != null) {
        if (foreground && (virtual || demo || theory != null)) try {
            withContext(Dispatchers.IO) { piano.play() }
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) { message = tr("无法播放声音") }
    }
    LaunchedEffect(demo) {
        if (!demo || score == null) return@LaunchedEffect
        reset()
        val start = SystemClock.elapsedRealtime()
        var sounding = emptyList<CourseScore.Tone>()
        val groups = score.groups
        val active = ArrayList<CourseScore.Tone>()
        var gi = 0
        var lastBeat = -1.0
        while (isActive) {
            val now = (SystemClock.elapsedRealtime() - start) * bpm / 60000.0
            if (now >= score.end) break
            // 按拍往前推: 只留还按着的音 (通常几个), 不再每 16ms 对全曲 filter / lastOrNull (长曲 O(n))
            while (gi < groups.size && groups[gi].first().beat <= now) {
                active.addAll(groups[gi])
                lastBeat = groups[gi].first().beat
                gi++
            }
            val next = active.filter { now < it.beat + it.length }
            active.clear()
            active.addAll(next)
            if (next != sounding) {
                (sounding - next.toSet()).forEach { piano.key(it.pitch, false) }
                (next - sounding.toSet()).forEach { piano.key(it.pitch, true) }
                held = next.map { it.pitch }.toSet()
                sounding = next
            }
            beat = lastBeat
            delay(16)
        }
        cancel()
    }
    val playKey = remember(virtual, demo, countdown, connected) {
        { pitch: Int, down: Boolean ->
            if (!down) {
                input.key(pitch, false)
                piano.key(pitch, false)
            } else if (virtual && !demo && countdown == 0 && connected) {
                input.key(pitch, true)
                piano.key(pitch, true)
            }
        }
    }

    if (theory != null) {
        TheoryRoom(theory, input, piano, held, playKey, virtual, connected, formal, message, foreground,
            { options = true }, leave, onMark)
    } else if (score != null) Column(Modifier.fillMaxSize().background(o.bg).padding(horizontal = 8.dp)) {
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
            TextButton({ if (locked) cancel() else leave() }, enabled = !busy) {
                Text(tr(if (locked) "取消" else "返回"))
            }
            Text(piece.getString("title"), Modifier.widthIn(max = 180.dp), color = o.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text("$bpm BPM", color = o.accent, fontSize = 13.sp)
            TextButton({ options = true }, enabled = !locked) {
                Text(if (virtual) tr("触屏键盘") else if (connected) "MIDI ✓" else "MIDI …")
            }
            TextButton({ demo = !demo; if (!demo) cancel() }, enabled = demo || !locked) {
                Text(tr(if (demo) "停止" else "示范试听"))
            }
            Button({
                if (recording) {
                    recording = false
                    connected = false
                    piano.silence()
                    runCatching {
                        val notes = MusicMidi.notes(MusicMidi.read(input.stop()))
                        CoursePerformance.evaluate(piece, notes) to CourseMusicReview(piece, notes, bpm.toDouble())
                    }.onSuccess { (mark, take) -> onMark(mark, take) }.onFailure { message = it.message ?: tr("操作失败") }
                    session++
                } else {
                    message = ""
                    reset()
                    countdown = if (prep >= 0) prep else if (piece.optString("kind") == "sight_reading")
                        piece.optInt("prep_sec", 30).coerceAtLeast(0) else 3
                    recording = countdown == 0
                }
            }, enabled = connected && !busy && !demo && countdown == 0 && (!recording || count > 0)) {
                Text(when {
                    countdown > 0 -> "$countdown s"
                    recording -> tr("评分") + " · $count"
                    else -> tr("开始录制")
                })
            }
        }
        val warning = error.ifEmpty { message }
        Text(warning.ifEmpty { piece.optString("tips") }, color = if (warning.isEmpty()) o.text else o.danger,
            fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        CourseStaff(score, minOf(first, score.measures-bars), bars, beat, notation, Modifier.fillMaxWidth().weight(1f))
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
            TextButton({ first = maxOf(0, first-bars) }, enabled = first > 0) { Text("◀") }
            Text("${first+1}–${minOf(first+bars,score.measures)} / ${score.measures}", color = o.text)
            TextButton({ first = minOf(score.measures-bars, first+bars) }, enabled = first+bars < score.measures) { Text("▶") }
            TextButton({ reset() }, enabled = !locked) { Text(tr("回到开头")) }
            TextButton({ auto = !auto; prefs.edit().putBoolean("follow", auto).apply() }) {
                Text(tr("自动翻页") + if (auto) " ✓" else " –")
            }
            TextButton({ metro = !metro }) { Text(tr("节拍器") + if (metro) " ✓" else " –") }
            TextButton({ options = true }, enabled = !locked) { Text(tr("练琴设置")) }
        }
        CourseKeyboard(score.keys, held, playKey, Modifier.fillMaxWidth().height(if (virtual) 68.dp else 40.dp))
    }
    if (options) AlertDialog(onDismissRequest = { options = false }, containerColor = o.bg,
        confirmButton = { TextButton({ options = false }) { Text(tr("返回")) } },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(piece.optString("tips"), color = o.text)
                if (message.isNotEmpty()) Text(message, color = o.accent)
                TextButton({ selectPort("") }) {
                    Text(tr("触屏键盘") + if (virtual) " ✓" else "")
                }
                ports.forEach { port ->
                    TextButton({ selectPort(port.id()) }) { Text(port.name + if (selected == port.id() && connected) " ✓" else "") }
                }
                if (ports.isEmpty()) Dim(tr("未连接 MIDI 设备"))
                TextButton({
                    if (scan) {
                        input.stopBluetoothScan()
                        scan = false
                        message = ""
                    } else permission.launch(if (Build.VERSION.SDK_INT >= 31) arrayOf(
                        Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
                    else arrayOf(Manifest.permission.ACCESS_FINE_LOCATION))
                }) { Text(tr(if (scan) "停止搜索" else "搜索蓝牙 MIDI")) }
                if (score != null) {
                    Text("$speed%  ·  $bpm / ${piece.getInt("target_bpm")} BPM", color = o.text)
                    Slider(speed.toFloat(), { speed = it.toInt() }, valueRange = 60f..100f, steps = 7)
                    Dim(tr("录制延时"))
                    Row(Modifier.horizontalScroll(rememberScrollState())) {
                        for (s in listOf(-1, 0, 3, 5, 10, 30)) TextButton({
                            prep = s
                            prefs.edit().putInt("delay", s).apply()
                        }) { Text((if (s < 0) tr("自动") else "$s s") + if (s == prep) " ✓" else "") }
                    }
                    Dim(tr("拍位 · 手别 音名 × 时值"))
                    Text(notation, color = o.text)
                }
            }
        })
}

@Composable
internal fun LandscapePractice() {
    val ctx = LocalContext.current
    DisposableEffect(ctx) {
        val activity = generateSequence<Context>(ctx) { (it as? ContextWrapper)?.baseContext }
            .filterIsInstance<Activity>().firstOrNull()
        val previous = activity?.requestedOrientation
        activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        onDispose { if (previous != null) activity.requestedOrientation = previous }
    }
}
