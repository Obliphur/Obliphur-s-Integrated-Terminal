package com.obliphur.oit.ui

import android.annotation.SuppressLint
import android.webkit.WebView
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.obliphur.oit.core.tr
import org.json.JSONObject

import com.obliphur.oit.core.visualBlock

// 列表只显示入口，避免每条历史消息都创建 WebView。
@Composable
internal fun VisualReply(text: String, enabled: Boolean = true, plain: @Composable (String) -> Unit) {
    if (!enabled || "```oit" !in text) {
        plain(text)
        return
    }
    var selected by remember(text) { mutableStateOf<String?>(null) }
    var start = 0
    for (m in visualBlock.findAll(text)) {
        val raw = m.groupValues[1]
        if (raw.length > 2_000_000) continue
        val title = remember(raw) { runCatching { JSONObject(raw).getString("title") }.getOrNull() } ?: continue
        text.substring(start, m.range.first).takeIf { it.isNotBlank() }?.let { plain(it) }
        OutlinedButton(onClick = { selected = raw }, modifier = Modifier.padding(6.dp)) {
            Text("⤢  " + title.take(100).ifBlank { tr("展开展示") })
        }
        start = m.range.last + 1
    }
    text.substring(start).takeIf { it.isNotBlank() }?.let { plain(it) }
    selected?.let { VisualPanel(it) { selected = null } }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun VisualPanel(raw: String, close: () -> Unit) {
    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxWidth(.96f).fillMaxHeight(.86f)) {
            Column {
                TextButton(onClick = close) { Text("×") }
                AndroidView(modifier = Modifier.fillMaxSize(), factory = { context ->
                    fun asset(name: String) = context.assets.open(name).bufferedReader().use { it.readText() }
                    val data = JSONObject.quote(raw).replace("<", "\\u003c")
                    val html = """
                        <!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
                        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">
                        <style>${asset("widgets.css")} body{margin:0} .oit-visual>div{max-height:none}</style>
                        <body><script>${asset("widgets.js")}
                        const raw = $data;
                        if (!OitVisual.render(document.body,raw,false)) document.body.textContent=raw;
                        </script></body>
                    """.trimIndent()
                    WebView(context).apply {
                        settings.allowFileAccess = false
                        settings.allowContentAccess = false
                        settings.blockNetworkLoads = true
                        settings.javaScriptEnabled = true
                        loadDataWithBaseURL(null, html, "text/html", "UTF-8", null)
                    }
                }, onReset = null, onRelease = { it.destroy() })
            }
        }
    }
}
