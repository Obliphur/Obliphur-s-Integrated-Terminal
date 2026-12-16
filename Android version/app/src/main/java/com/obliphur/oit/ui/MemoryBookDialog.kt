package com.obliphur.oit.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.obliphur.oit.core.Comm
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.time.LocalDate

private val kinds = linkedMapOf("" to "全部", "fact" to "事实", "preference" to "偏好", "boundary" to "边界",
    "episode" to "共同经历", "experience" to "互动经验", "commitment" to "承诺", "followup" to "回访", "live" to "实时事件")
private val states = mapOf("active" to "有效", "waiting" to "待结果", "asked" to "已问过", "deferred" to "已改期",
    "done" to "已完成", "cancelled" to "已取消", "superseded" to "已更正", "expired" to "已过期", "paused" to "已暂停")
private val origins = mapOf("manual" to "手动录入", "user" to "用户原话", "ai" to "角色原话", "legacy" to "旧记忆", "inferred" to "推测")

@Composable
internal fun MemoryBookDialog(comm: Comm, dismiss: () -> Unit) {
    val o = LocalOit.current
    val owner = remember { comm.pid }
    val generation = remember { comm.clearTsForVoice() }
    var rows by remember { mutableStateOf(comm.memoryRows()) }
    var selected by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("") }
    var edit by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("") }
    var showOriginal by remember { mutableStateOf(false) }
    val current = rows.firstOrNull { it.optString("id") == selected }
    LaunchedEffect(Unit) {
        var last = -1
        while (comm.pid == owner && generation == comm.clearTsForVoice()) {
            if (comm.version != last) {
                last = comm.version
                rows = comm.memoryRows()
            }
            delay(450)
        }
        dismiss()
    }
    fun save(action: String, text: String = "", due: String = "") {
        if (generation != comm.clearTsForVoice() || !comm.memoryUpdate(owner, if (action == "add") "" else selected, action, text, due)) {
            message = "保存失败，请检查内容和日期，或重新选择这条记忆。"
            return
        }
        message = ""
        edit = ""
        showOriginal = false
        rows = comm.memoryRows()
        if (action in listOf("delete", "correct", "add")) { selected = ""; kind = ""; query = "" }
    }
    Dialog(dismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxWidth(.95f).fillMaxHeight(.9f).imePadding(), color = o.bg, shape = RoundedCornerShape(20.dp)) {
            Column(Modifier.padding(14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("记忆簿 · " + comm.personaTitle(comm.personaName()), Modifier.weight(1f), color = o.text,
                        fontWeight = FontWeight.Bold, fontSize = 18.sp, maxLines = 1)
                    TextButton({ edit = "add"; message = "" }) { Text("新增", color = o.accent) }
                    TextButton(onClick = dismiss) { Text("关闭", color = o.dim) }
                }
                OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(), singleLine = true,
                    placeholder = { Text("搜索内容、来源或日期") })
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for ((key, title) in kinds) FilterChip(kind == key, { kind = key }, { Text(title) })
                }
                if (message.isNotBlank() && edit.isEmpty()) Text(message, color = o.danger)
                val filtered = rows.filter { row ->
                    (kind.isEmpty() || row.optString("kind") == kind) && (query.isBlank() || listOf(row.optString("text"),
                        row.optString("scope"), row.optString("since"), row.optString("due"), states[row.optString("status")].orEmpty(),
                        origins[row.optString("source")].orEmpty()).any { it.contains(query.trim(), true) })
                }
                if (filtered.isEmpty()) Text(if (rows.isEmpty()) "还没有记忆" else "未找到匹配的记忆", color = o.dim, modifier = Modifier.padding(16.dp))
                LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(filtered, key = { it.optString("id") }) { row ->
                        val id = row.optString("id")
                        val expanded = id == selected
                        val source = origins[row.optString("source")] ?: "待核实"
                        val status = row.optString("status")
                        val pinned = row.optBoolean("pinned")
                        val muted = row.optBoolean("muted")
                        Column(Modifier.fillMaxWidth().background(o.card, RoundedCornerShape(12.dp)).clickable {
                            selected = if (expanded) "" else id
                            showOriginal = false; message = ""
                        }.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(listOfNotNull(kinds[row.optString("kind")], source, states[status],
                                if (pinned) "已固定" else null, if (muted) "禁止主动提及" else null).joinToString(" · "), color = o.accent, fontSize = 13.sp)
                            Text(row.optString("text"), color = o.text)
                            val due = row.optString("due")
                            if (due.isNotEmpty()) Text("回访日  $due", color = o.warn)
                            if (expanded) {
                                val labels = listOf("since" to "开始", "until" to "截止", "scope" to "适用条件")
                                for ((key, label) in labels) row.optString(key).takeIf { it.isNotBlank() }?.let { Text("$label  $it", color = o.dim) }
                                val previous = rows.associateBy { it.optString("id") }
                                var old = row.optString("supersedes")
                                val seen = mutableSetOf<String>()
                                while (old.isNotBlank() && seen.add(old)) {
                                    val item = previous[old] ?: break
                                    Text("此前  " + item.optString("text"), color = o.dim)
                                    old = item.optString("supersedes")
                                }
                                Row(Modifier.horizontalScroll(rememberScrollState())) {
                                    TextButton({ showOriginal = !showOriginal }) { Text(if (showOriginal) "收起原文" else "查看原文") }
                                    if (status !in listOf("done", "cancelled", "expired", "superseded")) {
                                        TextButton({ edit = "correct" }) { Text("纠正") }
                                        TextButton({ save(if (pinned) "unpin" else "pin") }) { Text(if (pinned) "取消固定" else "固定") }
                                        TextButton({ save(if (muted) "unmute" else "mute") }) { Text(if (muted) "允许主动提及" else "禁止主动提及") }
                                        TextButton({ edit = "defer" }) { Text("安排回访") }
                                        TextButton({ save("done") }) { Text("已完成") }
                                    }
                                    TextButton({ edit = "delete" }) { Text("删除", color = o.danger) }
                                }
                                if (showOriginal) {
                                    val original by produceState("正在查找原文…", id, row.optLong("ts")) {
                                        value = withContext(Dispatchers.IO) { comm.memoryEvidence(owner, id) }.ifEmpty { "本机没有对应原文" }
                                    }
                                    Text(original, color = o.dim)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    if (edit == "delete" && current != null) Confirm("删除记忆", "只删除这条记忆，保留原始聊天。此操作会同步到其他设备。", true,
        { edit = "" }) { edit = ""; save("delete") }
    if (edit in listOf("add", "correct", "defer") && (edit == "add" || current != null)) {
        var content by remember(edit, selected) { mutableStateOf(if (edit == "correct") current?.optString("text").orEmpty() else "") }
        var due by remember(edit, selected) { mutableStateOf(if (edit == "add") "" else current?.optString("due").orEmpty()) }
        val valid = (edit == "defer" || content.isNotBlank()) &&
            (due.isBlank() && edit != "defer" || runCatching { LocalDate.parse(due.trim()) }.isSuccess)
        AlertDialog(onDismissRequest = { edit = "" }, title = { Text(when (edit) { "defer" -> "安排回访"; "correct" -> "纠正记忆"; else -> "新增记忆" }) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (edit != "defer") OutlinedTextField(content, { content = it }, label = { Text("内容") }, maxLines = 6)
                    OutlinedTextField(due, { due = it }, label = { Text("回访日 YYYY-MM-DD") }, singleLine = true)
                    if (message.isNotBlank()) Text(message, color = o.danger)
                }
            }, confirmButton = { TextButton({ save(edit, content.trim(), due.trim()) }, enabled = valid) { Text("保存") } },
            dismissButton = { TextButton({ edit = "" }) { Text("取消") } })
    }
}
