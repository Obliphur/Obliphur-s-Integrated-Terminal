package com.obliphur.oit.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.CourseCatalog
import com.obliphur.oit.core.CourseDefinition
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.CourseTopic
import com.obliphur.oit.core.tr
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDate

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun CourseScreen(go: (String) -> Unit) {
    val core = OitApp.instance.core
    val store = remember(core.dir) { CourseProgressStore(core.dir) }
    val courses = remember { CourseCatalog.courses() }
    var activeCourseId by remember { mutableStateOf(store.activeCourse()) }
    var section by remember { mutableStateOf("today") }
    var refresh by remember { mutableIntStateOf(0) }
    var status by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    val course = courses.firstOrNull { it.id == activeCourseId } ?: courses.first()
    val curriculum = remember(course.id) { CourseCatalog.curriculum(course.id) }
    val tracks = course.tracks.ifEmpty { listOf("study") }
    var activeTrack by remember(course.id) {
        mutableStateOf(store.activeTrack(course.id).takeIf { it in tracks } ?: tracks.first())
    }
    var activeTopicId by remember(course.id, activeTrack) { mutableStateOf(store.activeTopic(course.id, activeTrack)) }
    var selectedStage by remember(course.id) { mutableIntStateOf(store.stage(course.id)) }
    val topics = curriculum?.topics.orEmpty()
    val selectedTopic = topics.firstOrNull { it.id == activeTopicId }
    val today = LocalDate.now().toString()
    val allSessions = remember(course.id, refresh) { store.sessions(course.id) }
    val todaySessions = allSessions.filter { it.optString("date") == today }
    val totalTodayMinutes = todaySessions.sumOf { it.optInt("minutes") }
    val enabledCourses = remember(refresh, activeCourseId) { store.enabledCourses() }
    val reportSubmitted = remember(refresh, course.id) { store.reportSubmitted(course.id) }
    val palette = LocalOit.current

    Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Heading(tr("长期课程"))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            courses.forEach { item ->
                val selected = item.id == course.id
                Surface(
                    color = if (selected) palette.accent else palette.card,
                    shape = RoundedCornerShape(18.dp),
                    modifier = Modifier.clickable {
                        if (store.selectCourse(item.id)) {
                            activeCourseId = item.id
                            section = "today"
                            status = ""
                            refresh += 1
                        } else status = tr("课程设置保存失败")
                    },
                ) {
                    Text(
                        text = item.name,
                        color = if (selected) palette.onAccent else palette.text,
                        fontSize = 13.sp,
                        modifier = Modifier.padding(horizontal = 13.dp, vertical = 8.dp),
                    )
                }
            }
        }

        OitCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(course.name, color = palette.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    Text(
                        text = if (course.optional) tr("可选课程") else tr("内置课程"),
                        color = palette.dim,
                        fontSize = 13.sp,
                    )
                }
                val enabled = course.id in enabledCourses
                PlainButton(
                    text = tr(if (enabled) "移除课程" else "添加课程"),
                    enabled = !enabled || enabledCourses.size > 1,
                ) {
                    val ok = store.setCourseEnabled(course.id, !enabled)
                    if (ok) {
                        activeCourseId = store.activeCourse()
                        status = ""
                        refresh += 1
                    } else status = tr("至少保留一门课程")
                }
            }
            if (course.description.isNotBlank()) Dim(course.description, Modifier.padding(top = 8.dp), size = 13)
            if (course.tracks.isNotEmpty()) {
                Segmented(course.tracks.map { it to trackLabel(course.id, it) }, activeTrack) { next ->
                    activeTrack = next
                    selectedStage = store.stage(course.id)
                    status = ""
                }
            }
            Segmented(
                options = listOf("today" to tr("今日学习"), "outline" to tr("课程目录"), "archive" to tr("学习档案")),
                selected = section,
                onSelect = { section = it; status = "" },
            )
        }

        if (selectedTopic != null) {
            CourseTopicDetail(
                course = course,
                topic = selectedTopic,
                track = activeTrack,
                locked = !store.isUnlocked(course.id, activeTrack, selectedTopic.id),
                studied = store.isStudied(course.id, selectedTopic.id, activeTrack),
                onBack = { activeTopicId = ""; status = "" },
                onSaveStudy = { minutes, note ->
                    val ok = store.recordStudy(course.id, course.name, activeTrack, selectedTopic, minutes, note)
                    status = tr(if (ok) "学习记录已保存" else "学习记录保存失败")
                    if (ok) refresh += 1
                },
                onAskTeacher = { question ->
                    sending = true
                    status = ""
                    scope.launch {
                        val error = try {
                            withContext(Dispatchers.IO) {
                                val stems = store.recentQuestionStems(course.id, selectedTopic.id)
                                core.comm.send(courseTeacherPrompt(course, selectedTopic, question, stems))
                            }
                        } catch (failure: Exception) {
                            failure.message ?: tr("消息发送失败")
                        }
                        sending = false
                        if (error.isEmpty()) go("comm") else status = error
                    }
                },
                sending = sending,
            )
        } else when (section) {
            "outline" -> CourseOutline(
                course = course,
                topics = topics,
                stages = curriculum?.stages.orEmpty(),
                stage = store.stage(course.id),
                selectedStage = selectedStage,
                track = activeTrack,
                store = store,
                onStage = { selectedStage = it },
                onOpen = { topic ->
                    activeTopicId = topic.id
                    if (store.isUnlocked(course.id, activeTrack, topic.id)) store.setActiveTopic(course.id, activeTrack, topic.id)
                    refresh += 1
                },
            )
            "archive" -> CourseArchive(course, allSessions)
            else -> CourseToday(
                course = course,
                track = activeTrack,
                stage = store.stage(course.id),
                topics = topics,
                sessions = todaySessions,
                totalMinutes = totalTodayMinutes,
                reportSubmitted = reportSubmitted,
                onContinue = {
                    val resumeId = store.activeTopic(course.id, activeTrack)
                    val resume = topics.firstOrNull { it.id == resumeId && store.isUnlocked(course.id, activeTrack, it.id) }
                        ?: topics.firstOrNull { store.isUnlocked(course.id, activeTrack, it.id) }
                    if (resume != null) {
                        activeTopicId = resume.id
                        store.setActiveTopic(course.id, activeTrack, resume.id)
                    } else section = "outline"
                },
                onSendReport = {
                    if (todaySessions.isNotEmpty() && !sending && !reportSubmitted) {
                        val summary = dailyReport(course, today, todaySessions)
                        val reportId = withContext(Dispatchers.IO) {
                            store.beginReport(course.id, course.name, today, summary)
                        }
                        if (reportId == null) {
                            status = tr("日报保存失败")
                        } else {
                            sending = true
                            val prompt = "请根据这份课程学习日报反馈实际学习情况，指出一项值得保持的做法和一项可执行的下一步。只依据记录，不推断未记录的成绩或完成情况。\n\n$summary"
                            val error = try {
                                withContext(Dispatchers.IO) { core.comm.setCourseReviewDraft(prompt); core.comm.send("") }
                            } catch (failure: Exception) {
                                failure.message ?: tr("消息发送失败")
                            }
                            val saved = withContext(Dispatchers.IO) { store.finishReport(course.id, reportId, error.isEmpty()) }
                            sending = false
                            if (error.isNotEmpty()) status = error
                            else if (!saved) status = tr("日报已发送，但状态保存失败")
                            else {
                                status = tr("日报已发送")
                                refresh += 1
                                go("comm")
                            }
                        }
                    }
                },
                sending = sending,
            )
        }
        if (status.isNotEmpty()) Dim(status, color = if (status.contains("失败") || status.contains("无法")) palette.danger else palette.accent)
    }
}

@Composable
private fun CourseOutline(
    course: CourseDefinition,
    topics: List<CourseTopic>,
    stages: List<com.obliphur.oit.core.CourseStage>,
    stage: Int,
    selectedStage: Int,
    track: String,
    store: CourseProgressStore,
    onStage: (Int) -> Unit,
    onOpen: (CourseTopic) -> Unit,
) {
    val palette = LocalOit.current
    if (stages.isNotEmpty()) {
        Segmented(stages.map { it.id.toString() to tr("Stage {stage}", "stage" to it.id) }, selectedStage.toString()) {
            onStage(it.toIntOrNull() ?: stage)
        }
        stages.firstOrNull { it.id == selectedStage }?.let { current ->
            OitCard {
                Text(current.title, color = palette.text, fontWeight = FontWeight.Bold)
                Dim(current.summary, Modifier.padding(top = 5.dp), size = 13)
                Dim(tr("当前课程阶段：Stage {stage}", "stage" to stage), Modifier.padding(top = 6.dp), size = 12)
            }
        }
    }
    val visibleTopics = if (stages.isEmpty()) topics else topics.filter { it.stage == selectedStage }
    visibleTopics.forEach { topic ->
        val locked = !store.isUnlocked(course.id, track, topic.id)
        val studied = store.isStudied(course.id, topic.id, track)
        OitCard(modifier = Modifier.clickable { onOpen(topic) }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(topic.title, color = palette.text, fontWeight = FontWeight.SemiBold)
                    Dim(topic.outline, Modifier.padding(top = 5.dp), size = 13)
                }
                Spacer(Modifier.width(8.dp))
                Dim(
                    when {
                        locked -> tr("未解锁")
                        studied -> tr("已学习")
                        else -> tr("可学习")
                    },
                    color = if (locked) palette.dim else palette.accent,
                    size = 12,
                )
            }
        }
    }
    if (visibleTopics.isEmpty()) Dim(tr("暂无课程单元"))
}

@Composable
private fun CourseTopicDetail(
    course: CourseDefinition,
    topic: CourseTopic,
    track: String,
    locked: Boolean,
    studied: Boolean,
    onBack: () -> Unit,
    onSaveStudy: (Int, String) -> Unit,
    onAskTeacher: (String) -> Unit,
    sending: Boolean,
) {
    val palette = LocalOit.current
    var minutes by remember(course.id, topic.id) { mutableStateOf("25") }
    var note by remember(course.id, topic.id) { mutableStateOf("") }
    var question by remember(course.id, topic.id) { mutableStateOf("") }
    var inputError by remember(course.id, topic.id) { mutableStateOf("") }

    PlainButton(tr("← 返回课程"), onClick = onBack)
    OitCard {
        Text(topic.title, color = palette.text, fontWeight = FontWeight.Bold, fontSize = 19.sp)
        if (topic.stage != null) Dim(tr("Stage {stage}", "stage" to topic.stage), Modifier.padding(top = 4.dp), size = 12)
        Dim(topic.outline, Modifier.padding(top = 10.dp))
        if (topic.teachingFocus.isNotBlank()) {
            Heading(tr("学习重点"))
            Dim(topic.teachingFocus)
        }
        if (topic.prerequisites.isNotEmpty()) {
            Heading(tr("前置模块"))
            Dim(topic.prerequisites.joinToString("、"))
        }
    }

    if (topic.mustMemorize.isNotEmpty()) {
        OitCard {
            Heading(tr("记忆要点"))
            topic.mustMemorize.forEachIndexed { index, item ->
                Text("${index + 1}. $item", color = palette.text, fontSize = 14.sp, modifier = Modifier.padding(top = 7.dp))
            }
        }
    }

    OitCard {
        Heading(tr("课堂提问"))
        Dim(tr("可以请老师讲解本节内容、出题，或检查你的作答。"), size = 13)
        OutlinedTextField(
            value = question,
            onValueChange = { question = it.take(4000) },
            label = { Text(tr("问题或作答")) },
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
            minLines = 3,
            maxLines = 7,
        )
        AccentButton(
            text = tr(if (sending) "正在发送" else "向老师提问"),
            enabled = !sending && question.isNotBlank(),
            modifier = Modifier.padding(top = 8.dp),
        ) { onAskTeacher(question.trim()) }
    }

    OitCard {
        Heading(tr("记录学习"))
        if (locked) Dim(tr("本单元尚未解锁，完成前置课程考核后即可记录学习。"), color = palette.dim)
        else {
            if (studied) Dim(tr("已有本单元的学习记录"), color = palette.accent)
            OutlinedTextField(
                value = minutes,
                onValueChange = { minutes = it.filter(Char::isDigit).take(3) },
                label = { Text(tr("学习分钟")) },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                singleLine = true,
            )
            OutlinedTextField(
                value = note,
                onValueChange = { note = it.take(1200) },
                label = { Text(tr("学习笔记或反思")) },
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                minLines = 2,
                maxLines = 6,
            )
            if (inputError.isNotEmpty()) Dim(inputError, Modifier.padding(top = 5.dp), color = palette.danger)
            AccentButton(tr("保存学习记录"), modifier = Modifier.padding(top = 8.dp)) {
                val amount = minutes.toIntOrNull()
                if (amount == null || amount !in 1..720) inputError = tr("请输入 1 到 720 之间的分钟数")
                else {
                    inputError = ""
                    onSaveStudy(amount, note.trim())
                    note = ""
                }
            }
        }
    }
}

@Composable
private fun CourseToday(
    course: CourseDefinition,
    track: String,
    stage: Int,
    topics: List<CourseTopic>,
    sessions: List<org.json.JSONObject>,
    totalMinutes: Int,
    reportSubmitted: Boolean,
    onContinue: () -> Unit,
    onSendReport: suspend () -> Unit,
    sending: Boolean,
) {
    val palette = LocalOit.current
    val scope = rememberCoroutineScope()
    OitCard {
        Heading(tr("今日学习"))
        Text(tr("已记录 {count} 次，共 {minutes} 分钟", "count" to sessions.size, "minutes" to totalMinutes), color = palette.text)
        Dim(tr("课程阶段：Stage {stage}", "stage" to stage), Modifier.padding(top = 4.dp), size = 13)
        if (topics.isNotEmpty()) PlainButton(tr("继续上课"), modifier = Modifier.padding(top = 8.dp), onClick = onContinue)
    }
    if (sessions.isEmpty()) {
        OitCard { Dim(tr("今天还没有学习记录。打开课程目录选择单元后，可以保存学习时间和笔记。")) }
    } else {
        sessions.forEach { session ->
            OitCard {
                Text(session.optString("unit_title", session.optString("unit")), color = palette.text, fontWeight = FontWeight.SemiBold)
                Dim(tr("{minutes} 分钟 · {track}", "minutes" to session.optInt("minutes"), "track" to trackLabel(course.id, session.optString("track", track))), Modifier.padding(top = 4.dp), size = 12)
                if (session.optString("note").isNotBlank()) Dim(session.optString("note"), Modifier.padding(top = 6.dp), size = 13)
            }
        }
        if (reportSubmitted) {
            OitCard { Dim(tr("今日学习日报已提交"), color = palette.accent) }
        } else {
            AccentButton(
                text = tr(if (sending) "正在提交日报" else "提交今日学习日报"),
                enabled = !sending,
                modifier = Modifier.fillMaxWidth(),
            ) { scope.launch { onSendReport() } }
        }
    }
}

@Composable
private fun CourseArchive(course: CourseDefinition, sessions: List<org.json.JSONObject>) {
    val palette = LocalOit.current
    val totalMinutes = sessions.sumOf { it.optInt("minutes") }
    OitCard {
        Heading(tr("学习档案"))
        Text(tr("共记录 {count} 次学习，累计 {minutes} 分钟", "count" to sessions.size, "minutes" to totalMinutes), color = palette.text)
    }
    sessions.asReversed().take(60).forEach { session ->
        OitCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(session.optString("date"), color = palette.dim, fontSize = 12.sp)
                Spacer(Modifier.width(10.dp))
                Text(session.optString("unit_title", session.optString("unit")), color = palette.text, fontWeight = FontWeight.SemiBold)
            }
            Dim(tr("{minutes} 分钟 · {track}", "minutes" to session.optInt("minutes"), "track" to trackLabel(course.id, session.optString("track"))), Modifier.padding(top = 4.dp), size = 12)
            if (session.optString("note").isNotBlank()) Dim(session.optString("note"), Modifier.padding(top = 6.dp), size = 13)
        }
    }
    if (sessions.isEmpty()) OitCard { Dim(tr("学习记录会显示在这里。")) }
}

private fun trackLabel(courseId: String, track: String): String = when (courseId to track) {
    "music" to "theory" -> tr("乐理与练耳")
    "music" to "performance" -> tr("演奏与视奏")
    "literature" to "reading" -> tr("文本细读")
    "english" to "drill" -> tr("听写与词汇")
    "english" to "writing" -> tr("写作表达")
    else -> tr("综合学习")
}

private fun courseTeacherPrompt(
    course: CourseDefinition, topic: CourseTopic, question: String, stems: List<String>,
): String = buildString {
    appendLine("我正在学习「${course.name}」的「${topic.title}」。请围绕本节课程内容回应我的问题，必要时给一道练习并根据我的作答反馈。")
    if (stems.isNotEmpty()) {
        appendLine("若要出题，请参考本模块近期题干摘要（由新到旧），变换考查角度，避免重复或只改数字。")
        stems.forEach { appendLine("- $it") }
    }
    append("\n${question.take(4000)}")
}

private fun dailyReport(course: CourseDefinition, date: String, sessions: List<org.json.JSONObject>): String = buildString {
    appendLine("课程学习日报")
    appendLine("日期：$date")
    appendLine("课程：${course.name}")
    appendLine("记录课次：${sessions.size}")
    appendLine("学习时长：${sessions.sumOf { it.optInt("minutes") }} 分钟")
    sessions.forEachIndexed { index, session ->
        appendLine("${index + 1}. ${session.optString("unit_title", session.optString("unit"))} · ${session.optInt("minutes")} 分钟")
        session.optString("note").takeIf { it.isNotBlank() }?.let { appendLine("学习笔记：$it") }
    }
}
