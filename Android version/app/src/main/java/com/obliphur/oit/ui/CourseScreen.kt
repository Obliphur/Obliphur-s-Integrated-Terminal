package com.obliphur.oit.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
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
import com.obliphur.oit.ai.Ai
import org.json.JSONObject
import kotlinx.coroutines.delay
import com.obliphur.oit.core.CourseCatalog
import com.obliphur.oit.core.CoursePractice
import com.obliphur.oit.core.CourseDefinition
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.CourseTopic
import com.obliphur.oit.core.tr
import com.obliphur.oit.core.questionText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDate

@Composable
fun CourseScreen(scroll: androidx.compose.foundation.ScrollState, go: (String) -> Unit) {
    val core = OitApp.instance.core
    val store = remember(core.dir) { CourseProgressStore(core.dir) }
    val courses = remember { CourseCatalog.courses() }
    var activeCourseId by remember { mutableStateOf(store.activeCourse()) }
    var section by rememberSaveable { mutableStateOf("overview") }
    var refresh by remember { mutableIntStateOf(0) }
    var status by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    val course = courses.firstOrNull { it.id == activeCourseId } ?: courses.first()
    val curriculum = remember(course.id) { CourseCatalog.curriculum(course.id) }
    val tracks = course.tracks.ifEmpty { listOf("study") }
    var activeTrack by rememberSaveable(course.id) {
        mutableStateOf(store.activeTrack(course.id).takeIf { it in tracks } ?: tracks.first())
    }
    var activeTopicId by rememberSaveable(course.id, activeTrack) { mutableStateOf("") }
    var selectedStage by rememberSaveable(course.id) { mutableIntStateOf(store.stage(course.id)) }
    val topics = curriculum?.topics.orEmpty()
    val selectedTopic = topics.firstOrNull { it.id == activeTopicId }
    var today by remember { mutableStateOf(LocalDate.now().toString()) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(15000)
            today = LocalDate.now().toString()
        }
    }
    val drafts = rememberSaveableStateHolder()
    val stage = remember(course.id, refresh) { store.stage(course.id) }
    val unlocked = remember(course.id, activeTrack, refresh) {
        if (activeTrack == "study") topics.map { it.id }.toSet() else store.unlockedUnits(course.id, activeTrack)
    }
    var practiceMode by rememberSaveable(course.id, activeTrack, activeTopicId) { mutableStateOf("") }
    val needsHistory = selectedTopic != null || section in listOf("teacher", "external", "archive")
    val turns = remember(course.id, refresh, needsHistory) { if (needsHistory) store.turns(course.id) else emptyList() }
    val assessments = remember(course.id, refresh) { store.assessments(course.id) }
    val allSessions = remember(course.id, refresh) { store.sessions(course.id) }
    val todaySessions = allSessions.filter { it.optString("date") == today }
    val totalTodayMinutes = todaySessions.sumOf { it.optInt("minutes") }
    val enabledCourses = remember(refresh, activeCourseId) { store.enabledCourses() }
    val reportSubmitted = remember(refresh, course.id, today) { store.reportSubmitted(course.id, today) }
    val palette = LocalOit.current

    val enabled = courses.filter { it.id in enabledCourses }
    val passed = assessments.filter { it.optString("track") == activeTrack && it.optString("grade") in listOf("pass", "excellent") }
        .map { it.optString("unit") }.toSet()
    val studied = allSessions.filter { it.optString("track") == activeTrack }.map { it.optString("unit") }.toSet() + passed
    val workspace = section in listOf("overview", "modules", "settings")
    fun navigate(next: String) {
        section = next
        activeTopicId = ""
        status = ""
    }
    fun openCourse(id: String) {
        if (store.selectCourse(id)) {
            activeCourseId = id
            navigate("today")
            refresh++
        } else status = tr("课程设置保存失败")
    }
    BackHandler(selectedTopic != null || section != "overview") {
        navigate(if (selectedTopic != null) section else "overview")
    }
    LaunchedEffect(section, course.id, activeTrack, activeTopicId, practiceMode) { scroll.scrollTo(0) }
    if (selectedTopic != null && practiceMode.isNotEmpty() && selectedTopic.id in unlocked) {
        val practice = remember(course.id, activeTrack, selectedTopic.id, practiceMode) {
            CoursePractice(core.dir, course, activeTrack, selectedTopic, practiceMode)
        }
        CoursePracticeScreen(practice, store, scroll, trackLabel(course.id, activeTrack)) { advance ->
            practiceMode = ""
            if (advance) {
                val next = topics.getOrNull(topics.indexOf(selectedTopic) + 1)
                if (next != null && store.isUnlocked(course.id, activeTrack, next.id)) {
                    store.setActiveTopic(course.id, activeTrack, next.id)
                    activeTopicId = next.id
                }
            }
            refresh++
            selectedStage = store.stage(course.id)
        }
        return
    }

    Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("OIT  /  " + tr("学习工作区"), Modifier.weight(1f), color = palette.text, fontWeight = FontWeight.Bold)
            Dim(if (workspace) today else course.shortLabel + if (course.tracks.isEmpty()) "" else " · Stage $stage",
                color = palette.accent, size = 13)
        }
        CourseNav(listOf("overview" to tr("学习总览"), "external" to tr("外部题目"),
            "settings" to tr("授课教师"), "modules" to tr("课程管理")), section, ::navigate)
        CourseNav(enabled.map { it.id to it.name }, if (workspace) "" else course.id, ::openCourse)
        if (workspace) {
            when (section) {
                "overview" -> CourseOverview(enabled, store, today, refresh, ::openCourse)
                "settings" -> TeacherSettings(store)
                else -> courses.forEach { item ->
                    val added = item.id in enabledCourses
                    OitCard {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(item.name, Modifier.weight(1f), fontWeight = FontWeight.Bold, color = palette.text)
                            PlainButton(tr(if (added) "移除课程" else "添加课程"), !added || enabled.size > 1) {
                                if (store.setCourseEnabled(item.id, !added)) {
                                    activeCourseId = store.activeCourse()
                                    refresh++
                                    status = ""
                                } else status = tr("课程设置保存失败")
                            }
                        }
                        Dim(item.description, size = 13)
                    }
                }
            }
            if (status.isNotEmpty()) Dim(status, color = palette.danger)
            return@Column
        }
        if (course.tracks.size > 1) {
            Segmented(course.tracks.map { it to trackLabel(course.id, it) }, activeTrack) {
                navigate(section)
                activeTrack = it
                selectedStage = stage
            }
        }
        CourseNav(listOf("today" to tr("今日"), "teacher" to tr("教师对话"),
            "outline" to tr("大纲"), "archive" to tr("档案")), section, ::navigate)

        if (selectedTopic != null || section == "teacher" || section == "external") {
            val unit = selectedTopic?.id ?: section
            drafts.SaveableStateProvider("${course.id}:$activeTrack:$unit") {
                val locked = selectedTopic != null && unit !in unlocked
                if (selectedTopic != null) PlainButton(tr("← 返回课程")) { navigate(section) }
                if (selectedTopic != null && !locked) {
                    val options = buildList {
                        add("practice" to tr("沉浸练习"))
                        if (selectedTopic.stage != null) {
                            add("lesson" to tr("单元考核"))
                            if (selectedTopic.id.endsWith(".4") && remember(course.id, activeTrack, selectedTopic.id, refresh) {
                                CoursePractice(core.dir, course, activeTrack, selectedTopic, "exam").canExam()
                            }) add("exam" to tr("阶段考试"))
                        }
                    }
                    CourseNav(options, "") { practiceMode = it }
                    if (selectedTopic.stage == stage && selectedTopic.id.endsWith(".4") && options.none { it.first == "exam" }) {
                        Dim(tr("完成全部方向第 4 单元后开放阶段考试"))
                    }
                }
                if (!locked) Classroom(course, activeTrack, selectedTopic, unit, store, turns, { refresh++ }, go)
                if (selectedTopic != null) {
                    CourseTopicDetail(
                        course = course, topic = selectedTopic,
                        locked = locked, studied = unit in studied,
                        onSaveStudy = { minutes, note ->
                            val ok = store.recordStudy(course.id, course.name, activeTrack, selectedTopic, minutes, note)
                            status = tr(if (ok) "学习记录已保存" else "学习记录保存失败")
                            if (ok) refresh++
                            ok
                        },
                    )
                }
            }
        } else when (section) {
            "outline" -> CourseOutline(
                topics = topics,
                stages = curriculum?.stages.orEmpty(),
                stage = stage,
                selectedStage = selectedStage,
                unlocked = unlocked,
                studiedIds = studied,
                onStage = { selectedStage = it },
                onOpen = { topic ->
                    activeTopicId = topic.id
                    if (topic.id in unlocked) store.setActiveTopic(course.id, activeTrack, topic.id)
                    refresh += 1
                },
            )
            "archive" -> CourseArchive(course, allSessions, turns, assessments)
            else -> CourseToday(
                course = course,
                track = activeTrack,
                stage = stage,
                topics = topics,
                sessions = todaySessions,
                assessments = assessments.filter { it.optString("date") == today },
                totalMinutes = totalTodayMinutes,
                reportSubmitted = reportSubmitted,
                onContinue = {
                    val resumeId = store.activeTopic(course.id, activeTrack)
                    val resume = topics.firstOrNull { it.id == resumeId && it.id in unlocked }
                        ?: topics.firstOrNull { it.id in unlocked }
                    if (resume != null) {
                        activeTopicId = resume.id
                        store.setActiveTopic(course.id, activeTrack, resume.id)
                    } else section = "outline"
                },
                onSendReport = { scope.launch {
                    if (todaySessions.isNotEmpty() && !sending && !reportSubmitted) {
                        sending = true
                        val date = today
                        val summary = dailyReport(course, date, todaySessions)
                        val reportId = withContext(Dispatchers.IO) {
                            store.beginReport(course.id, course.name, date, summary)
                        }
                        if (reportId == null) {
                            sending = false
                            status = tr("日报保存失败")
                        } else {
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
                                if (activeCourseId == course.id && section == "today" && activeTopicId.isEmpty()) go("comm")
                            }
                        }
                    }
                } },
                sending = sending,
            )
        }
        if (status.isNotEmpty()) Dim(status, color = if (status.contains("失败") || status.contains("无法")) palette.danger else palette.accent)
    }
}

@Composable
private fun CourseOutline(
    topics: List<CourseTopic>,
    stages: List<com.obliphur.oit.core.CourseStage>,
    stage: Int,
    selectedStage: Int,
    unlocked: Set<String>,
    studiedIds: Set<String>,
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
    var query by rememberSaveable { mutableStateOf("") }
    OutlinedTextField(query, { query = it.take(80) }, Modifier.fillMaxWidth(),
        label = { Text(tr("搜索单元")) }, singleLine = true)
    val visibleTopics = if (query.isBlank()) topics.filter { stages.isEmpty() || it.stage == selectedStage }
        else topics.filter { "${it.id} ${it.title} ${it.outline}".contains(query.trim(), ignoreCase = true) }
    visibleTopics.forEach { topic ->
        val locked = topic.id !in unlocked
        val studied = topic.id in studiedIds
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
    if (visibleTopics.isEmpty()) Dim(tr(if (query.isBlank()) "暂无课程单元" else "没有匹配的单元"))
}

@Composable
private fun CourseTopicDetail(
    course: CourseDefinition,
    topic: CourseTopic,
    locked: Boolean,
    studied: Boolean,
    onSaveStudy: (Int, String) -> Boolean,
) {
    val palette = LocalOit.current
    var minutes by rememberSaveable { mutableStateOf("25") }
    var note by rememberSaveable { mutableStateOf("") }
    var inputError by remember(course.id, topic.id) { mutableStateOf("") }

    if (locked || topic.teachingFocus.isNotBlank() || topic.prerequisites.isNotEmpty()) OitCard {
        if (locked) {
            Text(topic.title, color = palette.text, fontWeight = FontWeight.Bold, fontSize = 19.sp)
            Dim(topic.outline, Modifier.padding(top = 10.dp))
        }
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
                    if (onSaveStudy(amount, note.trim())) note = ""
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
    assessments: List<JSONObject>,
    totalMinutes: Int,
    reportSubmitted: Boolean,
    onContinue: () -> Unit,
    onSendReport: () -> Unit,
    sending: Boolean,
) {
    val palette = LocalOit.current
    OitCard {
        Heading(tr("今日学习"))
        Text(tr("已记录 {count} 次，共 {minutes} 分钟", "count" to sessions.size, "minutes" to totalMinutes), color = palette.text)
        if (course.tracks.isNotEmpty()) Dim(tr("课程阶段：Stage {stage}", "stage" to stage), Modifier.padding(top = 4.dp), size = 13)
        if (topics.isNotEmpty()) PlainButton(tr("继续上课"), modifier = Modifier.padding(top = 8.dp), onClick = onContinue)
    }
    if (assessments.isNotEmpty()) OitCard {
        Heading(tr("今日考核"))
        assessments.asReversed().forEach { row ->
            Dim(trackLabel(course.id, row.optString("track")) + " · " + row.optString("unit"))
            CourseResult(row.optString("grade"), row.optDouble("score", 0.0))
        }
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
            var preview by remember { mutableStateOf(false) }
            PlainButton(tr("日报预览")) { preview = true }
            if (preview) androidx.compose.material3.AlertDialog(
                onDismissRequest = { preview = false },
                title = { Text(tr("日报预览")) },
                text = {
                    androidx.compose.foundation.lazy.LazyColumn {
                        item { Text(dailyReport(course, sessions.first().optString("date"), sessions)) }
                    }
                },
                confirmButton = {
                    AccentButton(tr("提交今日学习日报"), !sending) {
                        preview = false
                        onSendReport()
                    }
                },
                dismissButton = { PlainButton(tr("取消")) { preview = false } },
            )
            AccentButton(
                text = tr(if (sending) "正在提交日报" else "提交今日学习日报"),
                enabled = !sending,
                modifier = Modifier.fillMaxWidth(),
            ) { onSendReport() }
        }
    }
}

@Composable
private fun CourseArchive(course: CourseDefinition, sessions: List<JSONObject>, turns: List<JSONObject>, assessments: List<JSONObject>) {
    val palette = LocalOit.current
    val totalMinutes = sessions.sumOf { it.optInt("minutes") }
    OitCard {
        Heading(tr("学习档案"))
        Text(tr("共记录 {count} 次学习，累计 {minutes} 分钟", "count" to sessions.size, "minutes" to totalMinutes), color = palette.text)
    }
    var mode by remember { mutableStateOf("notes") }
    var turnLimit by remember(course.id) { mutableIntStateOf(10) }
    Segmented(listOf("notes" to tr("学习笔记"), "practice" to tr("课堂记录"), "scores" to tr("考核成绩")), mode) { mode = it }
    if (mode == "scores") {
        if (assessments.isEmpty()) Dim(tr("暂无考核成绩"))
        assessments.asReversed().take(turnLimit).forEach { row ->
            OitCard {
                Dim(row.optString("date") + " · " + trackLabel(course.id, row.optString("track")) + " · " + row.optString("unit"))
                CourseResult(row.optString("grade"), row.optDouble("score", 0.0))
                Dim(row.optJSONObject("meta")?.optString("feedback").orEmpty())
            }
        }
        if (turnLimit < assessments.size) PlainButton(tr("加载更多")) { turnLimit += 10 }
        return
    }
    if (mode == "practice") {
        val titles = remember(course.id) { CourseCatalog.curriculum(course.id)?.topics?.associate { it.id to it.title }.orEmpty() }
        turns.asReversed().take(turnLimit).forEach { row ->
            val unit = row.optString("unit")
            LessonTurn(row, titles[unit] ?: tr(if (unit == "external") "外部题目" else "教师对话"))
        }
        if (turnLimit < turns.size) PlainButton(tr("加载更多")) { turnLimit += 10 }
        if (turns.isEmpty()) Dim(tr("暂无课堂记录"))
        return
    }
    var limit by remember(course.id) { mutableIntStateOf(20) }
    sessions.asReversed().take(limit).forEach { session ->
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
    if (limit < sessions.size) PlainButton(tr("加载更多")) { limit += 20 }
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

@Composable
private fun CourseNav(options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        options.forEach { (id, label) ->
            if (id == selected) AccentButton(label) { onSelect(id) }
            else PlainButton(label) { onSelect(id) }
        }
    }
}

@Composable
private fun CourseOverview(courses: List<CourseDefinition>, store: CourseProgressStore, day: String,
                           refresh: Int, open: (String) -> Unit) {
    val palette = LocalOit.current
    val progress = remember(courses, day, refresh) { courses.associateWith { store.sessions(it.id) } }
    val today = progress.values.flatten().filter { it.optString("date") == day }
    OitCard(border = palette.accent) {
        Dim(tr("今日学习"), color = palette.accent)
        Text(tr("已记录 {count} 次，共 {minutes} 分钟", "count" to today.size,
            "minutes" to today.sumOf { it.optInt("minutes") }), color = palette.text,
            fontWeight = FontWeight.Bold, fontSize = 20.sp)
    }
    progress.forEach { (course, rows) ->
        OitCard(Modifier.clickable { open(course.id) }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(course.name, Modifier.weight(1f), color = palette.text, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                val minutes = rows.filter { it.optString("date") == day }.sumOf { it.optInt("minutes") }
                Dim(tr("今日 {minutes} 分钟", "minutes" to minutes), color = palette.accent, size = 13)
            }
            val total = remember(course.id) { CourseCatalog.curriculum(course.id)?.topics.orEmpty().size }
            val passed = remember(course.id, refresh) { store.assessments(course.id).filter {
                it.optString("mode") == "lesson" && it.optString("grade") in listOf("pass", "excellent")
            } }
            val count = (rows + passed).map { it.optString("unit") }.distinct().size
            val stage = remember(course.id, refresh) { store.stage(course.id) }
            Dim((if (course.tracks.isEmpty()) "" else "Stage $stage  ·  ") +
                tr("已学习 {count}/{total} 单元", "count" to count, "total" to total), Modifier.padding(top = 6.dp))
            Dim(rows.lastOrNull()?.optString("unit_title") ?: course.description, Modifier.padding(top = 6.dp), size = 13)
        }
    }
}

@Composable
private fun TeacherSettings(store: CourseProgressStore) {
    val config = remember { OitApp.instance.core.comm.aiConfig() }
    val settings = remember { store.teacherSettings() }
    var style by rememberSaveable { mutableStateOf(settings.optString("style")) }
    var message by remember { mutableStateOf("") }
    OitCard {
        Heading(tr("教师风格"))
        OutlinedTextField(style, { style = it.take(1200); message = "" }, Modifier.fillMaxWidth(),
            label = { Text(tr("授课偏好")) }, minLines = 3)
        Heading(tr("模型配置"))
        val options = listOf("" to tr("默认")) + config.configs().map { it.id to it.name }
        val roles = listOf("teacher" to tr("授课教师"), "generate" to tr("出题"), "grade" to tr("批改"))
        var selected by rememberSaveable {
            mutableStateOf(ArrayList(roles.map { (role, _) ->
                settings.optString(role).takeIf { id -> options.any { it.first == id } }.orEmpty()
            }))
        }
        roles.forEachIndexed { index, (_, title) ->
            Dim(title, Modifier.padding(vertical = 8.dp))
            Segmented(options, selected[index]) { id ->
                selected = ArrayList(selected).apply { set(index, id) }
                message = ""
            }
        }
        AccentButton(tr("保存"), modifier = Modifier.padding(top = 12.dp)) {
            roles.forEachIndexed { index, (role, _) -> settings.put(role, selected[index]) }
            message = tr(if (store.saveTeacher(settings.put("style", style.trim()))) "已保存" else "课程设置保存失败")
        }
        Dim(message)
    }
}

@Composable
private fun LessonTurn(row: JSONObject, title: String) {
    val palette = LocalOit.current
    OitCard {
        Dim(row.optString("date") + "  ·  " + title, size = 12, color = palette.accent)
        SelectionContainer {
            Column {
                Text(row.optString("input"), color = palette.dim, modifier = Modifier.padding(vertical = 8.dp))
                Text(row.questionText(row.optString("reply")), color = palette.text, fontSize = 15.sp, lineHeight = 23.sp)
            }
        }
    }
}

@Composable
private fun Classroom(course: CourseDefinition, track: String, topic: CourseTopic?, unit: String,
                      store: CourseProgressStore, turns: List<JSONObject>, refresh: () -> Unit, go: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    val comm = OitApp.instance.core.comm
    val history = turns.filter { it.optString("source") != "practice" && it.optString("track") == track && it.optString("unit") == unit }
    var input by rememberSaveable { mutableStateOf("") }
    var difficulty by rememberSaveable { mutableStateOf("基础") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var expanded by rememberSaveable { mutableStateOf(false) }
    val title = tr(if (unit == "external") "外部题目" else "教师对话")
    val label = trackLabel(course.id, track)
    var note by rememberSaveable(course.id, track, unit) { mutableStateOf("") }
    val exercise = history.lastOrNull { it.optString("action") == "generate" }?.let { it.questionText(it.optString("reply")) }
    fun request(action: String, text: String) {
        if (busy || text.isBlank()) return
        val prompt = if (action == "generate") note.trim() else ""
        busy = true
        error = ""
        scope.launch {
            try {
                val saved = withContext(Dispatchers.IO) {
                    val settings = store.teacherSettings()
                    val config = comm.aiConfig()
                    val role = if (action in listOf("grade", "generate")) action else "teacher"
                    val profile = settings.optString(role).takeIf { id -> config.configs().any { it.id == id } }
                        ?.let { config.profile(it) } ?: config.profile()
                    val system = buildString {
                        appendLine("你是${course.name}的授课教师。方向：$label。请用纯文本，跟随学习者的语言。")
                        appendLine(settings.optString("style"))
                        if (topic != null) {
                            appendLine("${topic.title}：${topic.outline}")
                            appendLine(topic.teachingFocus)
                            appendLine(topic.mustMemorize.joinToString("；").take(2000))
                        }
                        when (action) {
                            "generate" -> {
                                appendLine("出一道$difficulty 难度的完整练习，提供必要材料。只输出题干，不给答案、提示或解析。")
                                appendLine("以下为近期题干摘要，请更换考点或情境，避免重复或只换数字。")
                                appendLine(store.recentQuestionStems(course.id, unit).joinToString("\n"))
                            }
                            "grade" -> appendLine("根据下列题目批改本次作答，指出得分点、错误原因和订正建议。\n$exercise")
                            "explain" -> appendLine("结合具体例子讲解本节重点，最后留一个思考问题。")
                            else -> if (unit == "external") appendLine("分析用户提供的题目，解释思路和易错点。")
                        }
                    }
                    val context = if (action == "ask") history.takeLast(5).flatMap {
                        listOf("user" to it.optString("input"), "assistant" to it.questionText(it.optString("reply")))
                    } else emptyList()
                    val reply = Ai.chatMessages(profile, system, context + ("user" to if (prompt.isEmpty()) text else "$text\n【本次出题提示词】$prompt"),
                        maxTokens = 3000, temperature = if (action == "generate") 0.75 else 0.2).trim()
                    check(reply.isNotEmpty()) { tr("教师未返回内容") }
                    store.addTurn(course.id, track, unit, action, text, reply, prompt)
                }
                if (saved) {
                    if (action == "generate") note = ""
                    if (action == "ask" || action == "grade") input = ""
                    refresh()
                } else error = tr("学习记录保存失败")
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                error = failure.message ?: tr("消息发送失败")
            } finally {
                busy = false
            }
        }
    }
    if (topic != null) OitCard {
        Text(topic.title, color = LocalOit.current.text, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        Dim(topic.outline, Modifier.padding(vertical = 8.dp))
        Segmented(listOf("基础", "提高", "挑战").map { it to tr(it) }, difficulty) { if (!busy) difficulty = it }
        QuestionPromptField(note, busy) { note = it }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            PlainButton(tr("讲解本节"), !busy) { request("explain", tr("讲解本节")) }
            AccentButton(tr("出题"), !busy && input.isBlank()) { request("generate", tr("出题") + " · " + tr(difficulty)) }
        }
    }
    if (history.size > 1) {
        PlainButton(tr(if (expanded) "收起对话" else "查看前文")) { expanded = !expanded }
        if (expanded) history.dropLast(1).forEach { LessonTurn(it, title) }
    }
    history.lastOrNull()?.let { LessonTurn(it, title) }
    OitCard {
        if (exercise != null && history.last().optString("action") != "generate") {
            Heading(tr("当前题目"))
            Dim(exercise)
        }
        OutlinedTextField(input, { input = it.take(4000) }, Modifier.fillMaxWidth(), enabled = !busy,
            label = { Text(if (unit == "external") tr("题目或追问") else tr("问题或作答")) }, minLines = 3, maxLines = 9)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            AccentButton(tr(if (busy) "正在发送" else "提问"), !busy && input.isNotBlank()) { request("ask", input.trim()) }
            if (exercise != null) PlainButton(tr("提交批改"), !busy && input.isNotBlank()) { request("grade", input.trim()) }
        }
        if (topic != null) PlainButton(tr("发送到沟通"), !busy && input.isNotBlank()) {
            val text = input.trim()
            busy = true
            scope.launch {
                try {
                    val result = withContext(Dispatchers.IO) {
                        val stems = store.recentQuestionStems(course.id, unit)
                        val prompt = buildString {
                            appendLine("我正在学习「${course.name}」的「${topic.title}」· $label。")
                            if (stems.isNotEmpty()) appendLine("若要出题，请避免重复以下题干：" + stems.joinToString("\n"))
                            append(text)
                        }
                        comm.send(prompt)
                    }
                    if (result.isEmpty()) go("comm") else error = result
                } catch (failure: Exception) {
                    error = failure.message ?: tr("消息发送失败")
                } finally {
                    busy = false
                }
            }
        }
        if (error.isNotEmpty()) Dim(error, color = LocalOit.current.danger)
    }
}
