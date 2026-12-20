package com.obliphur.oit.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.OitApp
import com.obliphur.oit.ai.Ai
import com.obliphur.oit.core.ClassicalReading
import com.obliphur.oit.core.CourseProgressStore
import kotlinx.coroutines.*

@Composable
internal fun CourseClassicalPanel(store: CourseProgressStore, refresh: Int, onChange: () -> Unit,
                                 discuss: @Composable (ClassicalReading.Work) -> Unit) {
    val palette = LocalOit.current
    val scope = rememberCoroutineScope()
    val reading = remember(store, refresh) { store.classicalReading() }
    val current = reading.current
    var expanded by rememberSaveable(reading.selected) { mutableStateOf(current == null) }
    var loading by remember { mutableStateOf("") }
    var failure by remember { mutableStateOf("") }
    val busy = loading.isNotEmpty()

    fun request(work: ClassicalReading.Work? = null, reload: Boolean = false) {
        if (loading.isNotEmpty()) return
        failure = ""
        loading = when {
            work == null -> "AI 正在选篇…"
            work.loaded && !reload -> "正在打开…"
            else -> "AI 正在查找《${work.title}》…"
        }
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    val next = reading.request(work?.id.orEmpty(), reload) { system, text, sources ->
                        val config = OitApp.instance.core.comm.aiConfig()
                        val id = store.teacherSettings().optString("generate")
                        val profile = if (config.configs().any { it.id == id }) config.profile(id) else config.profile()
                        when {
                            sources == null -> Ai.chatMessages(profile.copy(taskEffort = "high"), system, listOf("user" to text),
                                maxTokens = 1800, temperature = 0.75)
                            Ai.webLocal(profile) -> {
                                val chosen = requireNotNull(work)
                                val results = Ai.webSearch("${chosen.title} ${chosen.author} 文言文 原文")
                                results.lines().chunked(3).forEach { row ->
                                    row.getOrNull(1)?.trim()?.takeIf { it.startsWith("https://") }?.let { sources.add(it) }
                                }
                                check(sources.isNotEmpty()) { "未搜到原文来源，请重试或另选篇目" }
                                Ai.chatMessages(profile.copy(taskEffort = "high"), system, listOf("user" to (text + "\n联网搜索结果：\n" + results)),
                                    maxTokens = 8000, temperature = 0.1, timeoutMs = 240000)
                            }
                            else -> Ai.webChat(profile.copy(taskEffort = "high"), system, listOf("user" to text), 16384, 0.1, 240000,
                                cache = false, onUsage = null, sourceUrls = sources)
                        }
                    }
                    ensureActive()
                    check(store.saveClassicalReading(next)) { "篇单已变动或保存失败，请重试" }
                }
                expanded = work == null
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (e: Exception) {
                failure = e.message?.take(140) ?: "未取得内容，请重试"
            } finally {
                loading = ""
                onChange()
            }
        }
    }

    OitCard {
        if (reading.items.isEmpty()) {
            Heading("文言文精读")
            AccentButton("AI 生成篇单", !busy, Modifier.fillMaxWidth().padding(top = 8.dp)) { request() }
        } else {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween) {
                if (current == null) Heading("文言文 · ${reading.items.size} 篇")
                else PlainButton(if (expanded) "收起篇单" else "切换篇目", !busy) { expanded = !expanded }
                PlainButton("换一批", !busy) { request() }
            }
        }
        if (busy) {
            LinearProgressIndicator(Modifier.fillMaxWidth().padding(vertical = 10.dp))
            Dim(loading, color = palette.accent)
        }
        if (failure.isNotEmpty()) Dim(failure, Modifier.padding(vertical = 8.dp), color = palette.danger)
        if (expanded || current == null) reading.items.forEachIndexed { index, work ->
            HorizontalDivider(Modifier.padding(top = 6.dp), color = palette.border)
            Row(Modifier.fillMaxWidth().clickable(enabled = !busy) { request(work) }
                .padding(top = 8.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Dim((index + 1).toString().padStart(2, '0'), Modifier.width(34.dp))
                Column(Modifier.weight(1f)) {
                    Text(work.title, fontWeight = FontWeight.SemiBold, color = palette.text, fontSize = 16.sp)
                    Dim(work.author)
                }
                Dim(when { work == current -> "精读中"; work.loaded -> "打开"; else -> "查原文" },
                    Modifier.padding(start = 6.dp), color = palette.accent)
            }
        }
    }
    if (current != null) {
        ClassicalText(current, busy) { request(current, reload = true) }
        discuss(current)
    }
}

@Composable
private fun ClassicalText(work: ClassicalReading.Work, busy: Boolean, reload: () -> Unit) {
    val palette = LocalOit.current
    val context = androidx.compose.ui.platform.LocalContext.current
    var selected by remember(work) { mutableStateOf("") }
    val words = remember(work) {
        Regex(work.notes.keys.sortedByDescending { it.length }.joinToString("|") { Regex.escape(it) })
    }
    OitCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(work.title, fontWeight = FontWeight.Bold, fontSize = 21.sp, color = palette.strong)
                Dim(work.author)
            }
            PlainButton("重新查找", !busy, onClick = reload)
        }
        Dim("出处：" + work.source, Modifier.padding(top = 6.dp))
        if (work.sourceUrl.isNotBlank()) {
            TextButton(onClick = { runCatching {
                context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW,
                    android.net.Uri.parse(work.sourceUrl)))
            } }) { Text("查看原文来源") }
        }
        HorizontalDivider(Modifier.padding(vertical = 12.dp), color = palette.border)
        work.paragraphs.forEach { paragraph ->
            val annotated = remember(work, paragraph, palette.accent) {
                buildAnnotatedString {
                    append("　　")
                    var start = 0
                    for (match in words.findAll(paragraph)) {
                        append(paragraph.substring(start, match.range.first))
                        val word = match.value
                        val style = SpanStyle(color = palette.accent, textDecoration = TextDecoration.Underline,
                            fontWeight = FontWeight.SemiBold)
                        withLink(LinkAnnotation.Clickable(word, TextLinkStyles(style)) { selected = word }) { append(word) }
                        start = match.range.last + 1
                    }
                    append(paragraph.substring(start))
                }
            }
            Text(annotated, Modifier.padding(bottom = 10.dp), color = palette.text, fontSize = 18.sp, lineHeight = 34.sp)
        }
    }
    work.notes[selected]?.let { note ->
        AlertDialog(onDismissRequest = { selected = "" }, title = { Text(selected) }, text = { Text(note) },
            confirmButton = { TextButton({ selected = "" }) { Text("关闭") } })
    }
}
