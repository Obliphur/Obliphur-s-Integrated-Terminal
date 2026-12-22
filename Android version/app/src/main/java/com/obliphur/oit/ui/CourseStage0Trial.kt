package com.obliphur.oit.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.core.strings
import com.obliphur.oit.core.tr
import org.json.JSONArray
import org.json.JSONObject

/** 三科 Stage 0 的本地演示、提示、独立任务与复测。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CourseStage0Trial(courseId: String, refresh: Int, onRefresh: () -> Unit) {
    val palette = LocalOit.current
    val pack = remember(courseId) {
        JSONObject(com.obliphur.oit.ai.ToolProtocol.resource("course_stage0.json"))
            .optJSONObject(courseId) ?: JSONObject()
    }
    val units = pack.optJSONObject("units") ?: JSONObject()
    var selected by rememberSaveable(courseId) { mutableStateOf("0.1") }
    val lesson = if (selected == "0.exam") pack.optJSONObject("exam") ?: JSONObject()
        else units.optJSONObject(selected) ?: JSONObject()
    OitCard(border = palette.accent) {
        Text(tr("Stage 0 个人试学"), color = palette.text, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        Dim(tr("试用期间 Stage 1–4 锁定；作答记录仅用于本机试学，不计正式成绩。"), Modifier.padding(top = 4.dp))
        FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("0.1", "0.2", "0.3", "0.4", "0.exam").forEach { id ->
                val examEnabled = id != "0.exam" || com.obliphur.oit.core.CourseProgressStore(
                    com.obliphur.oit.OitApp.instance.core.dir).stage0TrialExamReady(courseId)
                PlainButton(if (selected == id) "• $id" else id, enabled = examEnabled) { selected = id }
            }
        }
    }
    OitCard {
        Text(lesson.optString("title"), color = palette.text, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        Dim(lesson.optString("objective"), Modifier.padding(top = 5.dp))
        val demo = lesson.optJSONObject("demo")
        if (demo != null) {
            Heading(tr("看示范"))
            SelectionText(demo.optString("material"))
            Dim(demo.optString("steps"), Modifier.padding(top = 6.dp))
            Dim(tr("常见误区：{text}", "text" to demo.optString("pitfall")), Modifier.padding(top = 6.dp), color = palette.warn)
        }
    }
    val contentVersion = pack.optString("version").ifBlank { "stage0-2026.1" }
    val guidedRows = lesson.optJSONArray("guided_practice") ?: JSONArray()
    val skillIds = lesson.optJSONArray("skill_ids")?.strings().orEmpty()
    guidedSection(courseId, selected, guidedRows, refresh, onRefresh, skillIds, contentVersion)
    val exercise = lesson.optJSONArray("independent_tasks") ?: JSONArray()
    taskSection(courseId, selected, tr("独立迁移"), exercise, refresh, onRefresh, palette.warn,
        retest = false, requiredIndependentCount = exercise.length(), taskKind = "independent",
        skillIds = skillIds, contentVersion = contentVersion)
    val retest = lesson.optJSONArray("delayed_retests") ?: JSONArray()
    taskSection(courseId, selected, tr("延后复测 · 建议隔日独立完成"), retest, refresh, onRefresh, palette.accent,
        retest = true, requiredIndependentCount = exercise.length(), taskKind = "retest",
        skillIds = skillIds, contentVersion = contentVersion)
    listOf(tr("日常积累") to (lesson.optJSONArray("daily_collection") ?: JSONArray()),
        tr("设备/情境实践") to (lesson.optJSONArray("practice") ?: JSONArray())).forEach { (title, rows) ->
        if (rows.length() > 0) OitCard {
            Heading(title)
            repeat(rows.length()) { Dim("• ${rows.optString(it)}", Modifier.padding(top = 5.dp)) }
            if (courseId == "music") Dim(tr("没有键盘或 MIDI 时完成替代步骤，演奏能力保留为未测。"), Modifier.padding(top = 6.dp), color = palette.warn)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun guidedSection(
    courseId: String, unitId: String, rows: JSONArray, refresh: Int,
    onRefresh: () -> Unit, skillIds: List<String>, contentVersion: String,
) {
    if (rows.length() == 0) return
    val palette = LocalOit.current
    val store = remember { com.obliphur.oit.core.CourseProgressStore(com.obliphur.oit.OitApp.instance.core.dir) }
    val attempts = remember(courseId, refresh) { store.stage0Attempts(courseId) }
    OitCard {
        Heading(tr("带提示练习"))
        repeat(rows.length()) { index ->
            val task = rows.optJSONObject(index) ?: JSONObject()
            val taskId = task.optString("id")
            val saved = attempts.optJSONObject(taskId)
            val submitted = saved?.has("submitted_at") == true || saved?.has("updated_at") == true
            var answer by remember(courseId, unitId, taskId, refresh) {
                mutableStateOf(saved?.optString("answer").orEmpty())
            }
            var show by remember(courseId, unitId, taskId, refresh) { mutableStateOf(false) }
            var saveError by remember(courseId, unitId, taskId, refresh) { mutableStateOf("") }
            Text("${index + 1}. ${task.optString("prompt")}", color = palette.text, fontWeight = FontWeight.Medium,
                modifier = Modifier.padding(top = 8.dp))
            Dim(tr("提示一：{hint}", "hint" to task.optString("hint_1")), Modifier.padding(top = 4.dp))
            Dim(tr("提示二：{hint}", "hint" to task.optString("hint_2")), Modifier.padding(top = 2.dp))
            OutlinedTextField(answer, { answer = it.take(8000) }, Modifier.fillMaxWidth(),
                label = { Text(tr("先按提示尝试（不计正式成绩）")) }, minLines = 2, maxLines = 6,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                AccentButton(tr("保存引导练习"), answer.isNotBlank()) {
                    val err = store.saveStage0AttemptResult(
                        courseId, taskId, answer, unitId, "guided", 0,
                        task.optString("material_family"), task.optString("prompt"),
                        task.optJSONArray("criteria")?.strings().orEmpty(), skillIds, contentVersion,
                    )
                    if (err == null) { saveError = ""; onRefresh() }
                    else saveError = tr("引导练习保存失败，请重试。")
                }
                PlainButton(if (show) tr("收起反馈") else tr("查看反馈"), enabled = submitted) {
                    if (!show) store.markStage0Reference(courseId, taskId)
                    show = !show
                }
            }
            if (saveError.isNotBlank()) Dim(saveError, Modifier.padding(top = 4.dp), color = palette.warn, size = 12)
            if (show && submitted) Dim(task.optString("guidance"), Modifier.padding(top = 4.dp), color = palette.accent)
            Dim(if (submitted) tr("已保存引导稿，可查看反馈或继续修订。") else tr("保存引导稿后可查看反馈。"),
                Modifier.padding(top = 2.dp), color = palette.dim, size = 12)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun taskSection(courseId: String, unitId: String, title: String, rows: JSONArray, refresh: Int,
                        onRefresh: () -> Unit, accent: androidx.compose.ui.graphics.Color,
                        retest: Boolean, requiredIndependentCount: Int, taskKind: String,
                        skillIds: List<String>, contentVersion: String) {
    if (rows.length() == 0) return
    val store = remember { com.obliphur.oit.core.CourseProgressStore(com.obliphur.oit.OitApp.instance.core.dir) }
    val attempts = remember(courseId, refresh) { store.stage0Attempts(courseId) }
    OitCard {
        Heading(title)
        repeat(rows.length()) { index ->
            val task = rows.optJSONObject(index) ?: JSONObject()
            val taskId = task.optString("id")
            var answer by remember(courseId, unitId, taskId, refresh) {
                mutableStateOf(attempts.optJSONObject(taskId)?.optString("answer").orEmpty())
            }
            val saved = attempts.optJSONObject(taskId)
            val submitted = saved?.has("submitted_at") == true || saved?.has("updated_at") == true
            var show by remember(courseId, unitId, taskId, refresh) { mutableStateOf(false) }
            var saveError by remember(courseId, unitId, taskId, refresh) { mutableStateOf("") }
            Text("${index + 1}. ${task.optString("material_family")}", color = accent,
                fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 8.dp))
            SelectionText(task.optString("material"))
            Text(task.optString("prompt"), color = LocalOit.current.text, fontWeight = FontWeight.Medium,
                modifier = Modifier.padding(top = 5.dp))
            task.optJSONArray("criteria")?.let { criteria -> repeat(criteria.length()) { Dim("• ${criteria.optString(it)}") } }
            OutlinedTextField(answer, { answer = it.take(8000) }, Modifier.fillMaxWidth(),
                label = { Text(tr("试学作答（独立题不先看参考要点）")) }, minLines = 3, maxLines = 8,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                AccentButton(tr("本机保存，不计正式成绩"), answer.isNotBlank()) {
                    val criteria = task.optJSONArray("criteria")?.strings().orEmpty()
                    val err = store.saveStage0AttemptResult(
                        courseId, taskId, answer, unitId, taskKind, requiredIndependentCount,
                        task.optString("material_family"), task.optString("prompt"), criteria, skillIds, contentVersion,
                    )
                    if (err == null) { saveError = ""; onRefresh() }
                    else if (retest && err == "retest_requires_independent") {
                        saveError = tr("请先完成本单元全部独立题，再开始延后复测。")
                    } else if (retest && err == "retest_not_due") {
                        saveError = tr("请等待最后一次独立题提交满 24 小时后再保存复测。")
                    } else {
                        saveError = tr("试学稿保存失败，请重试。")
                    }
                }
                PlainButton(if (show) tr("收起参考要点") else tr("查看参考要点"), enabled = submitted) {
                    if (!show) store.markStage0Reference(courseId, taskId)
                    show = !show
                }
            }
            if (saveError.isNotBlank()) Dim(saveError, Modifier.padding(top = 4.dp), color = LocalOit.current.warn, size = 12)
            if (show && submitted) Dim(
                task.optString(if (taskKind == "guided") "guidance" else "answer_guidance"),
                Modifier.padding(top = 4.dp), color = LocalOit.current.accent)
            Dim(if (submitted) tr("已保存试学稿，可继续修订。") else tr("提交后可查看参考要点。"),
                Modifier.padding(top = 2.dp), color = LocalOit.current.dim, size = 12)
        }
    }
}

@Composable
private fun SelectionText(value: String) {
    androidx.compose.foundation.text.selection.SelectionContainer {
        Text(value, color = LocalOit.current.text, modifier = Modifier.padding(top = 5.dp))
    }
}
