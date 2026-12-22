package com.obliphur.oit.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.obliphur.oit.OitApp
import com.obliphur.oit.ai.Ai
import com.obliphur.oit.core.CourseDefinition
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.CourseStudio
import com.obliphur.oit.core.CourseTopic
import com.obliphur.oit.core.GaokaoLesson
import com.obliphur.oit.core.GaokaoTrack
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
private fun StudioRow(content: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        content()
    }
}

@Composable
internal fun CourseStudioPanel(
    course: CourseDefinition, topic: CourseTopic, lesson: GaokaoLesson, track: GaokaoTrack,
    store: CourseProgressStore, busy: Boolean, setBusy: (Boolean) -> Unit, refresh: () -> Unit,
) {
    val tabs = CourseStudio.modes(course.id)
    var mode by rememberSaveable { mutableStateOf("") }
    val holder = rememberSaveableStateHolder()
    OitCard {
        Heading("学习工坊 · " + lesson.title)
        StudioRow {
            tabs.forEach { (key, title) ->
                if (key == mode) AccentButton("收起 · " + title, !busy) { mode = "" }
                else PlainButton(title, !busy) { mode = key }
            }
        }
        if (mode in tabs) holder.SaveableStateProvider(mode) {
            StudioActivity(mode, tabs.getValue(mode), course, topic, lesson, track, store, busy, setBusy, refresh)
        }
    }
}

@Composable
private fun StudioActivity(
    mode: String, title: String, course: CourseDefinition, topic: CourseTopic, lesson: GaokaoLesson,
    track: GaokaoTrack, store: CourseProgressStore, busy: Boolean, setBusy: (Boolean) -> Unit, refresh: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val state = lesson.studio.optJSONObject(mode)
    val writing = mode == "writing"
    val prep = mode == "prep"
    val rows = state?.optJSONArray(if (writing) "drafts" else "turns")
    val count = rows?.length() ?: 0
    val last = rows?.optJSONObject(count - 1)
    val start = (prep || mode == "repair") && state == null
    val passed = state?.optBoolean("passed") == true
    val done = passed || count >= (if (writing) 5 else 6)
    val choices = if (start && prep) CourseStudio.candidates(topic, lesson, track) else emptyList()
    val stamp = state?.toString()?.hashCode()
    val draftKey = "${course.id}:${topic.id}:${lesson.id}:$mode"
    var target by rememberSaveable(draftKey) { mutableStateOf(state?.optString("topic").orEmpty().ifBlank { choices.firstOrNull().orEmpty() }) }
    var answer by rememberSaveable(draftKey) { mutableStateOf(if (writing) last?.optString("text").orEmpty() else "") }
    var selected by rememberSaveable(stamp) { mutableIntStateOf(count - 1) }
    var running by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var confirm by remember(stamp) { mutableStateOf(false) }
    fun submit(reset: Boolean = false) {
        if (busy || running) return
        val response = answer
        val focus = target
        running = true
        setBusy(true)
        error = ""
        scope.launch {
            try {
                val saved = withContext(Dispatchers.IO) {
                    val next = CourseStudio.update(course, topic, lesson, mode, response, focus, reset) { role, system, data ->
                        val config = OitApp.instance.core.comm.aiConfig()
                        val profile = store.teacherSettings().optString(role).takeIf { id -> config.configs().any { it.id == id } }
                            ?.let { config.profile(it) } ?: config.profile()
                        Ai.chatMessages(profile.copy(taskEffort = "high"), system, listOf("user" to data.toString()), maxTokens = 3000,
                            temperature = if (role == "generate") 0.7 else 0.2)
                    }
                    store.saveStudio(course.id, lesson, next)
                }
                check(saved) { "工坊记录保存失败" }
                if (reset) {
                    answer = ""
                    target = choices.firstOrNull().orEmpty()
                } else if (!writing) {
                    answer = ""
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                error = failure.message ?: "请求失败，请重试"
            } finally {
                running = false
                setBusy(false)
                refresh()
            }
        }
    }
    if (writing && count == 0) {
        OutlinedTextField(value = target, onValueChange = { target = it.take(1000) }, label = { Text("写作题目与要求") },
            enabled = !busy, modifier = Modifier.fillMaxWidth())
    } else if (writing) Dim(state?.optString("topic").orEmpty(), color = LocalOit.current.text)
    if (count > 0) {
        StudioRow {
            repeat(count) { idx ->
                val label = "第 " + (idx + 1) + (if (writing) " 稿" else " 轮")
                if (selected == idx) AccentButton(label) {}
                else PlainButton(label) { selected = idx }
            }
        }
        rows?.optJSONObject(selected)?.let { row ->
            Dim(row.optString("text"), color = LocalOit.current.text)
            Dim((if (writing) "修改反馈 · " else "学生回应 · ") + row.optString("feedback"), color = LocalOit.current.accent)
        }
    }
    if (prep && start) {
        StudioRow {
            (choices + "").forEach { point ->
                val label = point.ifBlank { "AI 推荐前置点" }
                if (target == point) AccentButton(label) {}
                else PlainButton(label, !busy) { target = point }
            }
        }
    }
    if ((prep || mode == "repair") && state != null) {
        if (prep) {
            Heading(state.optString("focus"))
            val outcome = when (state.optString("outcome")) {
                "confirmed" -> "确认候选错因"
                "ruled_out" -> "排除候选错因"
                "inconclusive" -> "证据不足"
                else -> ""
            }
            if (outcome.isNotBlank()) Dim("诊断结论 · " + outcome)
        }
        val question = state.optString("question")
        if (!prep) Dim(question, color = LocalOit.current.text)
        if (state.optString("text").isNotBlank()) {
            if (prep) Dim("上题 · " + state.optString("previous"))
            Dim("上次作答 · " + state.optString("text"))
            Dim((if (passed) "通过 · " else if (prep) "补习 · " else "再试一次 · ") + state.optString("feedback"), color = LocalOit.current.accent)
        }
        if (prep && !passed) Dim(question, color = LocalOit.current.text)
    }
    if (!start && !done) {
        val prompt = when (mode) {
            "writing" -> "第 " + (count + 1) + " 稿"
            "teach" -> if (count == 0) "试着向初学者讲解本节要点" else "回答学生的追问"
            "repair" -> "指出首处错误，说明理由并修正"
            else -> "写下答案与思路"
        }
        OutlinedTextField(value = answer, onValueChange = { answer = it.take(if (writing) 6000 else 3000) },
            label = { Text(prompt) }, enabled = !busy, minLines = if (writing) 6 else 3, modifier = Modifier.fillMaxWidth())
    }
    if (running) Dim("正在处理…")
    if (error.isNotBlank()) Dim(error, color = LocalOit.current.accent)
    StudioRow {
        if (!done) {
            val enabled = start || (answer.isNotBlank() && (!writing || (target.isNotBlank() && answer.trim() != last?.optString("text"))))
            val submitLabel = when {
                start -> if (prep) "开始诊断" else "生成纠错题"
                writing -> "提交本稿"
                mode == "teach" -> "请学生回应"
                else -> "提交作答"
            }
            AccentButton(submitLabel, !busy && enabled) { submit() }
        }
        if (state != null) PlainButton("重置" + title, !busy) { confirm = true }
    }
    if (confirm) AlertDialog(onDismissRequest = { confirm = false }, title = { Text("清空本节「" + title + "」的全部记录？") },
        confirmButton = { AccentButton("确认重置") { confirm = false; submit(true) } },
        dismissButton = { PlainButton("取消") { confirm = false } })
}
