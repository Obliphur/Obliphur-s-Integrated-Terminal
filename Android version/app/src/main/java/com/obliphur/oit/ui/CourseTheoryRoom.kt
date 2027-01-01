package com.obliphur.oit.ui

import android.os.SystemClock
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.obliphur.oit.core.*
import kotlinx.coroutines.delay

@Composable
internal fun TheoryRoom(drill: TheoryItem, input: MusicMidiInput, piano: CoursePiano,
                        held: Set<Int>, key: (Int, Boolean) -> Unit, virtual: Boolean, connected: Boolean,
                        formal: Boolean, message: String, foreground: Boolean, settings: () -> Unit,
                        leave: () -> Unit, mark: (CourseMark, CourseMusicReview?) -> Unit) {
    val o = LocalOit.current
    val staff = remember { drill.staff() }
    val whites = remember { (48..84).filter { it % 12 in listOf(0,2,4,5,7,9,11) } }
    var playing by remember { mutableStateOf(drill.sound.isNotEmpty()) }
    var replays by remember { mutableIntStateOf(0) }
    var started by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    var keys by remember { mutableStateOf(emptyList<Int>()) }
    var hint by remember { mutableStateOf(false) }
    fun reset() {
        keys = emptyList()
        input.resetTake()
        piano.silence()
        started = SystemClock.elapsedRealtime()
    }
    LaunchedEffect(playing, foreground) {
        if (!foreground || !playing) return@LaunchedEffect
        reset()
        val start = SystemClock.elapsedRealtime() + 350L
        try {
            for ((beat, chord) in drill.sound) {
                delay(start + (beat * 60000 / drill.bpm).toLong() - SystemClock.elapsedRealtime())
                chord.forEach { piano.key(it, true) }
                delay(if (drill.kind == "ear_rhythm_tap") 100L else 390L)
                chord.forEach { piano.key(it, false) }
            }
        } finally { piano.silence() }
        reset()
        playing = false
    }
    LaunchedEffect(connected, foreground, playing) {
        if (!connected || !foreground || playing || drill.choices.isNotEmpty()) return@LaunchedEffect
        reset()
        while (true) {
            if (input.noteCount != keys.size) keys = input.attacksSince(0)
            delay(32)
        }
    }
    fun submit(choice: String = "") {
        val elapsed = SystemClock.elapsedRealtime() - started
        val times = input.onsetTimes()
        val correct = drill.correct(keys, times, choice)
        mark(drill.mark(correct, elapsed, replays), CourseMusicReview.drill(drill, keys, times))
    }
    Column(Modifier.fillMaxSize().background(o.bg).padding(horizontal = 10.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            TextButton(leave) { Text(tr("返回")) }
            Text(drill.item.getString("prompt"), Modifier.weight(1f), color = o.text, maxLines = 2)
            if (drill.choices.isEmpty()) TextButton(settings, enabled = !playing) {
                Text(if (virtual) tr("触屏键盘") else if (connected) "MIDI ✓" else "MIDI …")
            }
            if (!formal) TextButton({ hint = !hint }) { Text(tr("提示")) }
            if (drill.sound.isNotEmpty()) TextButton({ replays++; playing = true }, enabled = !playing) {
                Text(tr(if (playing) "播放中" else "重听"))
            }
        }
        if (message.isNotEmpty()) Text(message, color = o.danger)
        if (hint) Text(drill.item.optString("hint"), color = o.accent)
        if (drill.choices.isNotEmpty()) {
            Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(rememberScrollState())) {
                drill.choices.forEach { option ->
                    OutlinedButton({ submit(option.getString("value")) }, enabled = !playing, modifier = Modifier.fillMaxWidth()) {
                        Text(option.getString("label"))
                    }
                }
            }
        } else {
            if (staff != null) CourseStaff(staff, 0, 1, -1.0, drill.item.getString("prompt"),
                Modifier.width(260.dp).align(Alignment.CenterHorizontally).weight(1f))
            else Spacer(Modifier.weight(1f))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("${keys.size} / ${drill.required}   " + keys.takeLast(8).joinToString(" ") { CoursePerformance.name(it) },
                    Modifier.weight(1f), color = o.text)
                TextButton({ reset() }, enabled = !playing && keys.isNotEmpty()) { Text(tr("重置")) }
                Button({ submit() }, enabled = !playing && connected && keys.size >= drill.required) { Text(tr("提交批改")) }
            }
            if (!playing) CourseKeyboard(whites, held, key, Modifier.fillMaxWidth().height(88.dp))
            else Spacer(Modifier.height(88.dp))
        }
    }
}
