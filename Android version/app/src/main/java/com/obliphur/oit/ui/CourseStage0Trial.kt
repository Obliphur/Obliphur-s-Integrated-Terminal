package com.obliphur.oit.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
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
import com.obliphur.oit.core.CourseScore
import com.obliphur.oit.core.strings
import com.obliphur.oit.core.tr
import org.json.JSONArray
import org.json.JSONObject

private fun stage0UnitOrder(id: String): Pair<Int, Int> {
    if (!id.contains(".")) return 999 to 999
    val (head, tail) = id.split(".", limit = 2)
    val stage = head.toIntOrNull() ?: 999
    if (tail == "exam") return stage to 999
    return stage to (tail.toIntOrNull() ?: 998)
}

private fun formatCitation(cit: JSONObject?): String {
    if (cit == null) return ""
    val parts = buildList {
        cit.optString("author").takeIf { it.isNotBlank() }?.let(::add)
        cit.optString("work").takeIf { it.isNotBlank() }?.let { add("《$it》") }
        cit.optString("edition").takeIf { it.isNotBlank() }?.let(::add)
    }
    val note = cit.optString("note").takeIf { it.isNotBlank() }?.let { "（$it）" }.orEmpty()
    return parts.joinToString(" · ") + note
}

private fun buildPreviewScore(media: JSONObject?): CourseScore? {
    if (media == null) return null
    val type = media.optString("type")
    if (type != "staff" && type != "midi_score") return null
    val payload = media.optJSONObject("payload") ?: return null
    val notes = payload.optJSONArray("notes") ?: return null
    if (notes.length() == 0) return null
    val filtered = JSONArray()
    repeat(notes.length()) { idx ->
        val n = notes.optJSONObject(idx) ?: return@repeat
        if (n.optBoolean("rest", false)) return@repeat
        val midi = n.optInt("midi", 60)
        val hand = n.optString("hand").ifBlank { if (midi < 60) "L" else "R" }
        filtered.put(JSONObject().apply {
            put("midi", midi)
            put("beat", n.optDouble("beat", idx.toDouble()))
            put("dur", n.optDouble("dur", 1.0))
            put("hand", hand)
            put("finger", n.optInt("finger", 0))
        })
    }
    if (filtered.length() == 0) return null
    val piece = JSONObject()
        .put("time_sig", payload.optString("time_sig").ifBlank { "4/4" })
        .put("clef", payload.optString("clef").ifBlank { "treble" })
        .put("notes", filtered)
    return runCatching { CourseScore(piece) }.getOrNull()
}

/** 三科 Stage 0 融合式本地演示、概念卡、对照例、提示、独立任务与复测。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CourseStage0Trial(courseId: String, refresh: Int, onRefresh: () -> Unit) {
    val palette = LocalOit.current
    val pack = remember(courseId) {
        JSONObject(com.obliphur.oit.ai.ToolProtocol.resource("course_stage0.json"))
            .optJSONObject(courseId) ?: JSONObject()
    }
    val units = pack.optJSONObject("units") ?: JSONObject()
    val orderedUnitIds = remember(courseId, pack) {
        units.keys().asSequence().toList()
            .sortedWith(compareBy({ stage0UnitOrder(it).first }, { stage0UnitOrder(it).second }, { it }))
    }
    var selected by rememberSaveable(courseId) { mutableStateOf(orderedUnitIds.firstOrNull() ?: "0.1") }
    val lesson = if (selected == "0.exam") pack.optJSONObject("exam") ?: JSONObject()
        else units.optJSONObject(selected) ?: JSONObject()
    val store = remember { com.obliphur.oit.core.CourseProgressStore(com.obliphur.oit.OitApp.instance.core.dir) }
    val examReady = remember(courseId, refresh) { store.stage0TrialExamReady(courseId) }
    val contentVersion = pack.optString("version").ifBlank { "stage0-2026.2" }

    OitCard(border = palette.accent) {
        Text(tr("Stage 0 完整样板课程"), color = palette.text, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        Dim(tr("试用期间 Stage 1–4 锁定；共 {n} 个单元 + 综合检验，作答仅存本机试学记录。", "n" to orderedUnitIds.size),
            Modifier.padding(top = 4.dp))
        FlowRow(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            (orderedUnitIds + "0.exam").forEach { id ->
                val enabled = id != "0.exam" || examReady
                PlainButton(if (selected == id) "• $id" else id, enabled = enabled) { selected = id }
            }
        }
    }
    OitCard {
        Text(lesson.optString("title"), color = palette.text, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        Dim(lesson.optString("objective"), Modifier.padding(top = 5.dp))
        val bm = lesson.optString("benchmark_ref")
        if (bm.isNotBlank()) Dim(tr("权威对标：{text}", "text" to bm), Modifier.padding(top = 4.dp), color = palette.accent, size = 12)
        val entry = lesson.optJSONObject("entry_check")
        if (entry != null && entry.optString("prompt").isNotBlank()) {
            Heading(tr("前置快速自测"))
            Dim(entry.optString("prompt"), Modifier.padding(top = 3.dp))
            Dim(entry.optString("pass_hint"), Modifier.padding(top = 2.dp), color = palette.dim, size = 12)
        }
        val demo = lesson.optJSONObject("demo")
        if (demo != null) {
            Heading(tr("看示范"))
            val cit = formatCitation(demo.optJSONObject("source_citation"))
            if (cit.isNotBlank()) Dim(tr("出处：{text}", "text" to cit), Modifier.padding(top = 3.dp), color = palette.dim, size = 12)
            SelectionText(demo.optString("material"))
            buildPreviewScore(demo.optJSONObject("media"))?.let { score ->
                CourseStaff(score, 0, 2, -1.0, lesson.optString("title"), Modifier.fillMaxWidth().height(120.dp).padding(top = 6.dp))
            }
            Dim(demo.optString("steps"), Modifier.padding(top = 6.dp))
            Dim(tr("常见误区：{text}", "text" to demo.optString("pitfall")), Modifier.padding(top = 6.dp), color = palette.warn)
        }
    }
    val concepts = lesson.optJSONArray("concept_brief") ?: JSONArray()
    if (concepts.length() > 0) OitCard {
        Heading(tr("核心概念与规则卡"))
        repeat(concepts.length()) { idx ->
            val card = concepts.optJSONObject(idx) ?: JSONObject()
            Text(card.optString("title"), color = palette.text, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = if (idx == 0) 4.dp else 10.dp))
            Dim(card.optString("body"), Modifier.padding(top = 3.dp))
            buildPreviewScore(card.optJSONObject("media"))?.let { score ->
                CourseStaff(score, 0, 2, -1.0, card.optString("title"), Modifier.fillMaxWidth().height(110.dp).padding(top = 4.dp))
            }
        }
    }
    val ec = lesson.optJSONObject("exemplar_contrast")
    if (ec != null && ec.optString("weak").isNotBlank() && ec.optString("strong").isNotBlank()) OitCard {
        Heading(ec.optString("title").ifBlank { tr("弱例 vs 强例对照") })
        Dim(tr("弱例：{text}", "text" to ec.optString("weak")), Modifier.padding(top = 4.dp), color = palette.warn)
        Dim(tr("强例：{text}", "text" to ec.optString("strong")), Modifier.padding(top = 4.dp), color = palette.accent)
        ec.optJSONArray("shifts")?.let { shifts ->
            repeat(shifts.length()) { Dim("• ${shifts.optString(it)}", Modifier.padding(top = 2.dp), color = palette.dim, size = 12) }
        }
    }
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
            task.optString("material").takeIf { it.isNotBlank() }?.let { SelectionText(it) }
            buildPreviewScore(task.optJSONObject("media"))?.let { score ->
                CourseStaff(score, 0, 2, -1.0, task.optString("prompt"), Modifier.fillMaxWidth().height(110.dp).padding(top = 4.dp))
            }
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
            val refOpened = saved?.optBoolean("reference_opened", false) == true
            var show by remember(courseId, unitId, taskId, refresh) { mutableStateOf(false) }
            var saveError by remember(courseId, unitId, taskId, refresh) { mutableStateOf("") }
            Text("${index + 1}. ${task.optString("material_family")}" + if (refOpened) " · 已看参考" else "", color = accent,
                fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 8.dp))
            val cit = formatCitation(task.optJSONObject("source_citation"))
            if (cit.isNotBlank()) Dim(tr("出处：{text}", "text" to cit), Modifier.padding(top = 2.dp), color = LocalOit.current.dim, size = 12)
            SelectionText(task.optString("material"))
            buildPreviewScore(task.optJSONObject("media"))?.let { score ->
                CourseStaff(score, 0, 2, -1.0, task.optString("prompt"), Modifier.fillMaxWidth().height(110.dp).padding(top = 4.dp))
            }
            Text(task.optString("prompt"), color = LocalOit.current.text, fontWeight = FontWeight.Medium,
                modifier = Modifier.padding(top = 5.dp))
            task.optJSONArray("criteria")?.let { criteria -> repeat(criteria.length()) { Dim("• ${criteria.optString(it)}") } }
            task.optJSONObject("rubric_levels")?.let { rub ->
                Dim(tr("合格线：{text}", "text" to rub.optString("pass")), Modifier.padding(top = 3.dp), color = LocalOit.current.dim, size = 12)
            }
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
                        saveError = tr("请等待最后一次独立题首次提交满 24 小时后再保存复测。")
                    } else if (err == "stage0_exam_requires_independent") {
                        saveError = tr("请先完成所有单元的独立任务，再提交综合检验。")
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
