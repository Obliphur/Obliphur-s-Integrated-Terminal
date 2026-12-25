package com.obliphur.oit.ui

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED
import android.speech.tts.UtteranceProgressListener
import android.speech.tts.Voice
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.obliphur.oit.core.EnglishLine
import com.obliphur.oit.core.englishLines
import com.obliphur.oit.core.tr
import java.util.Locale

/** 只保留当前句和一个待播句。所有系统回调切回主线程后再核对播放批次。 */
private class EnglishPlayback(private val lines: List<EnglishLine>) {
    companion object {
        // 循环练习弹窗可能同时显示多道听写题。
        private var active: EnglishPlayback? = null
    }

    private val main = Handler(Looper.getMainLooper())
    private var engine: TextToSpeech? = null
    private var generation = 0L
    private var enqueue: ((Int) -> Unit)? = null
    var voices by mutableStateOf<List<Voice>>(emptyList())
        private set
    var ready by mutableStateOf(false)
        private set
    var failed by mutableStateOf(false)
        private set
    var current by mutableIntStateOf(0)
        private set
    var playing by mutableStateOf(false)
        private set

    private val listener = object : UtteranceProgressListener() {
        private fun dispatch(id: String, callback: (Int) -> Unit) {
            main.post {
                if (playing && id.startsWith("$generation/")) callback(id.substringAfter('/').toInt())
            }
        }
        override fun onStart(id: String) = dispatch(id) { current = it }
        override fun onDone(id: String) = dispatch(id) {
            if (it == lines.lastIndex) stop() else enqueue?.invoke(it + 2)
        }
        @Deprecated("兼容系统回调")
        override fun onError(id: String) = dispatch(id) { stop(); failed = true }
    }

    fun open(ctx: Context) {
        engine = runCatching {
            TextToSpeech(ctx) { status ->
                main.post {
                    val tts = engine ?: return@post
                    ready = status == TextToSpeech.SUCCESS && tts.setOnUtteranceProgressListener(listener) == TextToSpeech.SUCCESS
                    failed = !ready
                    if (ready) voices = runCatching {
                        tts.voices.orEmpty().filter {
                            it.locale.language == "en" && KEY_FEATURE_NOT_INSTALLED !in it.features.orEmpty()
                        }.sortedWith(compareBy({ it.isNetworkConnectionRequired }, { -it.quality }, { it.name }))
                    }.getOrDefault(emptyList())
                }
            }
        }.getOrNull()
        if (engine == null) failed = true
    }

    fun stop(reset: Boolean = true) {
        generation++
        playing = false
        enqueue = null
        if (active === this) active = null
        if (reset) current = 0
        engine?.stop()
    }

    fun close() {
        stop()
        engine?.shutdown()
        engine = null
    }

    fun play(locale: Locale, speed: Float, bySpeaker: Map<String, Voice?>, from: Int = current) {
        val tts = engine ?: return
        if (from !in lines.indices || !ready) return
        active?.stop()
        active = this
        generation++
        current = from
        playing = true
        failed = false
        fun submit(index: Int) {
            if (index !in lines.indices || !playing) return
            val line = lines[index]
            val voice = bySpeaker[line.speaker]
            val ok = runCatching {
                val selected = if (voice != null) tts.setVoice(voice) else tts.setLanguage(locale)
                selected >= 0 && tts.setSpeechRate(speed) == TextToSpeech.SUCCESS &&
                    tts.speak(line.text, TextToSpeech.QUEUE_ADD, null, "$generation/$index") == TextToSpeech.SUCCESS
            }.getOrDefault(false)
            if (!ok) { stop(false); failed = true }
        }
        enqueue = ::submit
        submit(from)
        submit(from + 1)
    }
}

@Composable
internal fun CourseEnglishPlayer(text: String, showText: Boolean = false, defaultAccent: String = "GB") {
    val lines = remember(text) { englishLines(text) }
    if (lines.isEmpty()) return
    val ctx = LocalContext.current.applicationContext
    val owner = LocalLifecycleOwner.current
    val prefs = remember(ctx) { ctx.getSharedPreferences(com.obliphur.oit.OitApp.ENGLISH_TTS_PREFS, Context.MODE_PRIVATE) }
    val player = remember(ctx, lines, owner) { EnglishPlayback(lines) }
    DisposableEffect(player) {
        player.open(ctx)
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_STOP) player.stop() }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer); player.close() }
    }
    var accent by remember { mutableStateOf(prefs.getString("accent", defaultAccent) ?: defaultAccent) }
    var speed by remember { mutableStateOf(prefs.getString("speed", "1.0") ?: "1.0") }
    val locale = if (accent == "US") Locale.US else Locale.UK
    val speakers = remember(lines) { lines.map { it.speaker }.distinct() }
    val options = remember(player.voices, locale) { player.voices.filter { it.locale.country == locale.country } }
    val choices = remember(speakers, accent) {
        mutableStateMapOf<String, String>().apply {
            speakers.forEach { put(it, prefs.getString("$accent/$it", "").orEmpty()) }
        }
    }
    // 自动分配只使用本地声音。联网音色须用户主动选择。
    val local = options.filterNot { it.isNetworkConnectionRequired }
    val assigned = speakers.mapIndexed { i, name ->
        name to (options.find { it.name == choices[name] } ?: local.getOrNull(i % local.size.coerceAtLeast(1)))
    }.toMap()
    fun play(index: Int) = player.play(locale, speed.toFloat(), assigned, index)
    if (showText) {
        val accentColor = LocalOit.current.accent
        SelectionContainer {
            Text(buildAnnotatedString {
                append(text)
                if (player.playing) {
                    val line = lines[player.current]
                    addStyle(SpanStyle(background = accentColor.copy(alpha = .22f)), line.start, line.start + line.text.length)
                }
            }, color = LocalOit.current.text)
        }
    }
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            AccentButton(if (player.playing) tr("暂停") else tr("朗读"), player.ready) {
                if (player.playing) player.stop(false) else play(player.current)
            }
            PlainButton(tr("停止")) { player.stop() }
            if (lines.size > 1) Dim("${player.current + 1} / ${lines.size}")
        }
        if (lines.size > 1) Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            PlainButton(tr("上句"), player.ready && player.current > 0) { play(player.current - 1) }
            PlainButton(tr("重读"), player.ready) { play(player.current) }
            PlainButton(tr("下句"), player.ready && player.current < lines.lastIndex) { play(player.current + 1) }
        }
        var settings by remember(player) { mutableStateOf(false) }
        TextButton({ settings = !settings }) {
            Text(tr("语音设置") + " · " + (if (accent == "GB") tr("英音") else tr("美音")) + " · $speed×")
        }
        if (settings) {
            Segmented(listOf("GB" to tr("英音"), "US" to tr("美音")), accent) {
                player.stop(false); accent = it; prefs.edit().putString("accent", it).apply()
            }
            Segmented(listOf("0.6", "0.8", "1.0", "1.2").map { it to "$it×" }, speed) {
                player.stop(false); speed = it; prefs.edit().putString("speed", it).apply()
            }
            speakers.forEachIndexed { i, speaker ->
                var expanded by remember(player, accent, speaker) { mutableStateOf(false) }
                val label = if (speaker.isEmpty()) tr("朗读者") else if (showText) speaker else tr("人物") + (i + 1)
                Box {
                    TextButton({ expanded = true }) { Text("$label · " + (assigned[speaker]?.name ?: tr("系统默认")) + " ▾") }
                    DropdownMenu(expanded, { expanded = false }) {
                        fun pick(name: String) {
                            player.stop(false); expanded = false; choices[speaker] = name
                            prefs.edit().putString("$accent/$speaker", name).apply()
                        }
                        DropdownMenuItem(text = { Text(tr("自动分配")) }, onClick = { pick("") })
                        options.forEach { voice ->
                            val suffix = if (voice.isNetworkConnectionRequired) tr("（联网）") else ""
                            DropdownMenuItem(text = { Text(voice.name + suffix) }, onClick = { pick(voice.name) })
                        }
                    }
                }
            }
            if (speakers.size > 1 && assigned.values.distinct().size < speakers.size) Dim(tr("部分人物共用音色"))
        }
        if (player.failed) Dim(tr("朗读失败，请检查系统英语语音包或更换音色"), color = LocalOit.current.danger)
    }
}
