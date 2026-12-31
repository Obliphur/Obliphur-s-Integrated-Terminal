package com.obliphur.oit.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Checkbox
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.obliphur.oit.sync.OrchestraForm

/** 只在原任务详情内填写，打开系统网页与提交答复是两个独立动作。 */
@Composable
internal fun OrchestraFormEditor(
    form: OrchestraForm, draft: MutableMap<String, Any>, busy: Boolean, onLater: () -> Unit, onSubmit: (Boolean) -> Unit,
) {
    val o = LocalOit.current
    val context = LocalContext.current
    val answers = form.answers(draft)
    var error by remember { mutableStateOf("") }
    var declining by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Heading(form.title)
        for (f in answers.visible) key(f.id) {
            val current = draft[f.id] ?: f.initial
            val label = f.label + if (f.required) " *" else ""
            val change = { value: Any -> error = ""; draft[f.id] = value }
            when (f.type) {
                "link", "login" -> {
                    val link = requireNotNull(f.link)
                    Text(label, color = o.text)
                    Text(link.rawAuthority, color = o.accent)
                    PlainButton(if (f.type == "login") "前往登录 ↗" else "打开网页 ↗") {
                        runCatching {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link.toASCIIString())).addCategory(Intent.CATEGORY_BROWSABLE))
                        }.onFailure { error = "无法打开浏览器" }
                    }
                    FormCheck(if (f.type == "login") "我已完成登录" else "我已查看网页", current == true, change)
                }
                "select", "boolean" -> {
                    Text(label, color = o.text)
                    val options = if (f.type == "boolean") listOf("true" to "是", "false" to "否") else f.options.map { it to it }
                    Segmented(options, current?.toString().orEmpty()) { option ->
                        change(if (option == current?.toString()) "" else if (f.type == "boolean") option.toBoolean() else option)
                    }
                }
                "multi" -> {
                    Text(label, color = o.text)
                    val picked = (current as? List<*>)?.filterIsInstance<String>().orEmpty()
                    for (item in f.options) FormCheck(item, item in picked) { checked ->
                        change(if (checked) picked + item else picked - item)
                    }
                }
                else -> {
                    val hint = when (f.type) {
                        "date" -> "YYYY-MM-DD"
                        "time" -> "HH:mm"
                        "file" -> "电脑上的文件路径"
                        "directory" -> "电脑上的目录路径"
                        "number" -> listOfNotNull(f.min?.let { "≥ $it" }, f.max?.let { "≤ $it" }).joinToString("  ")
                        else -> ""
                    }
                    OutlinedTextField(current?.toString().orEmpty(), change, Modifier.fillMaxWidth(),
                        label = { Text(label) }, placeholder = { Text(hint) }, singleLine = f.type != "textarea", maxLines = 5,
                        keyboardOptions = KeyboardOptions(autoCorrectEnabled = false,
                            keyboardType = if (f.type == "number") KeyboardType.Decimal else KeyboardType.Text))
                }
            }
        }
        if (error.isNotEmpty()) Text(error, color = o.danger)
        AccentButton("提交并继续", !busy, Modifier.fillMaxWidth()) {
            if (answers.error != null) error = answers.error else onSubmit(false)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            PlainButton("稍后", !busy, Modifier.weight(1f), onClick = onLater)
            PlainButton("拒绝", !busy, Modifier.weight(1f)) { declining = true }
        }
    }
    if (declining) Confirm("拒绝信息表", form.title, danger = true, onDismiss = { declining = false }) {
        declining = false
        if (!busy) onSubmit(true)
    }
}

@Composable
private fun FormCheck(label: String, checked: Boolean, change: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().clickable { change(!checked) }, verticalAlignment = Alignment.CenterVertically) {
        Checkbox(checked, onCheckedChange = change)
        Text(label, color = LocalOit.current.text)
    }
}
