package com.obliphur.oit.ui

import android.graphics.Matrix
import android.media.ExifInterface
import android.provider.OpenableColumns
import java.io.ByteArrayInputStream
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.IconButton
import com.obliphur.oit.core.Cfg
import androidx.compose.runtime.collectAsState
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.text.input.KeyboardType
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.graphics.ImageBitmap
import kotlinx.coroutines.launch
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID
import com.obliphur.oit.OitApp
import com.obliphur.oit.ai.Ai
import com.obliphur.oit.core.ChatMsg
import com.obliphur.oit.core.Comm
import com.obliphur.oit.core.CommData
import com.obliphur.oit.core.CommSel
import com.obliphur.oit.core.CommShift
import com.obliphur.oit.core.CommText
import com.obliphur.oit.core.tr

// ════════════════ 沟通 (MECHANICS 24) ════════════════

internal fun chatUnread(previous: List<ChatMsg>, current: List<ChatMsg>, unread: Set<Int>): Set<Int> {
    val tail = previous.lastOrNull() ?: return emptySet()
    val boundary = current.indexOfLast { it.id == tail.id && it.uid == tail.uid }
    if (boundary < 0) return emptySet()
    val oldIds = previous.mapTo(hashSetOf()) { it.id }
    return current.filterIndexed { i, m ->
        m.role == "ai" && (m.id in unread || (i > boundary && m.id !in oldIds))
    }.mapTo(linkedSetOf()) { it.id }
}

@Composable
fun CommScreen(go: (String) -> Unit) {
    val o = LocalOit.current
    val core = OitApp.instance.core
    val comm = core.comm
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var readingSession by remember { mutableStateOf(false) }
    var readingSessionId by remember { mutableStateOf("") }
    LaunchedEffect(lifecycleOwner, comm.coreadUrl, comm.coreadAccessKey) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (isActive) {
                val bridgeState = if (comm.coreadUrl.isNotEmpty() && comm.coreadAccessKey.isNotEmpty()) withContext(Dispatchers.IO) {
                    runCatching {
                        val priorSession = readingSessionId
                        if (priorSession.isNotEmpty()) {
                            val heartbeat = java.net.URL("${comm.coreadUrl.trimEnd('/')}/v1/oit-chat/heartbeat").openConnection() as java.net.HttpURLConnection
                            heartbeat.connectTimeout = 1800; heartbeat.readTimeout = 1800
                            heartbeat.requestMethod = "POST"; heartbeat.doOutput = true
                            heartbeat.setRequestProperty("Content-Type", "application/json")
                            heartbeat.setRequestProperty("x-coread-key", comm.coreadAccessKey)
                            heartbeat.outputStream.use { it.write(org.json.JSONObject().put("session_id", priorSession).toString().toByteArray()) }
                            heartbeat.inputStream.close(); heartbeat.disconnect()
                        }
                        val connection = java.net.URL("${comm.coreadUrl.trimEnd('/')}/v1/oit-chat/state").openConnection() as java.net.HttpURLConnection
                        connection.connectTimeout = 1800; connection.readTimeout = 1800
                        connection.setRequestProperty("x-coread-key", comm.coreadAccessKey)
                        try { org.json.JSONObject(connection.inputStream.bufferedReader().use { it.readText() }) }
                        finally { connection.disconnect() }
                    }.getOrNull()
                } else null
                readingSessionId = bridgeState?.optString("session_id").orEmpty()
                val active = (bridgeState?.optBoolean("active") ?: false) &&
                    bridgeState?.optString("persona_pid") == comm.pid
                readingSession = active
                comm.readingMode = active
                comm.coreadSessionId = if (active) readingSessionId else ""
                delay(1600)
            }
        }
    }
    DisposableEffect(comm) {
        comm.onCoreadEnd = {
            val sessionId = readingSessionId
            val url = comm.coreadUrl
            val key = comm.coreadAccessKey
            Thread {
                runCatching {
                    val connection = java.net.URL("${url.trimEnd('/')}/v1/oit-chat/end").openConnection() as java.net.HttpURLConnection
                    connection.requestMethod = "POST"; connection.doOutput = true
                    connection.setRequestProperty("Content-Type", "application/json")
                    connection.setRequestProperty("x-coread-key", key)
                    connection.outputStream.use { it.write(org.json.JSONObject().put("session_id", sessionId).toString().toByteArray()) }
                    connection.inputStream.close(); connection.disconnect()
                }
            }.apply { isDaemon = true }.start()
        }
        onDispose { comm.onCoreadEnd = null }
    }
    fun openCoread(together: Boolean = true) {
        if (together && comm.pid.isBlank()) {
            core.toast(tr("请先选择聊天对象，再开始共读."), "warn")
            return
        }
        if (comm.coreadUrl.isBlank() || comm.coreadAccessKey.isBlank()) {
            core.toast(tr("请先在 Windows 的沟通页点击「阅读」启动阅读服务."), "warn")
            return
        }
        val mode = if (together) "coread" else "solo"
        val personaName = if (together) "&persona_name=${java.net.URLEncoder.encode(comm.aiName(), "UTF-8")}" else ""
        val url = "${comm.coreadUrl.trimEnd('/')}/?reading_mode=$mode&owner_key=${comm.coreadAccessKey}&access_key=${comm.coreadAccessKey}&persona_pid=${java.net.URLEncoder.encode(comm.pid, "UTF-8")}$personaName"
        runCatching { context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(url))) }
            .onFailure { core.toast(tr("无法打开共读网页."), "warn") }
    }
    DisposableEffect(comm) {
        comm.onCoreadOpen = { openCoread(true) }
        onDispose { comm.onCoreadOpen = null }
    }
    DisposableEffect(comm) {
        comm.setViewing(true)
        if (core.uiForeground) com.obliphur.oit.service.Notifier.clearComm(context)
        onDispose { comm.voice.stop(); comm.setViewing(false) }
    }
    var input by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(OitApp.instance.commDraft) {
        if (OitApp.instance.commDraft.isNotEmpty()) {
            input = OitApp.instance.commDraft
            OitApp.instance.commDraft = ""
        }
    }
    var askClear by remember { mutableStateOf(false) }
    var help by remember { mutableStateOf(false) }
    var readingChoice by remember { mutableStateOf(false) }
    var musicReview by remember { mutableStateOf(false) }
    var coAlarm by remember { mutableStateOf(false) }                           // 共时闹钟的弹窗
    var shiftDlg by remember { mutableStateOf(false) }                          // 起点平移的弹窗
    var shiftAsk by remember { mutableStateOf(comm.shiftAsking()) }              // 请求了起点平移, 等对方回复 (⏳)
    var jointAsk by remember { mutableStateOf(core.jointAsk) }                  // 合约页选好词条回来了: 输入开始时间
    var jointLine by remember { mutableStateOf(comm.packageDraftLabel() to comm.jointStatusText()) }
    var invite by remember { mutableStateOf(comm.jointInvite() != null) }          // 对方发起的联合行动: 等用户点 接受 / 拒绝
    var shareOn by remember { mutableStateOf(comm.shareOn()) }                     // share data 开着吗
    var shareAsk by remember { mutableStateOf(comm.shareAsking()) }                 // 已发送 share data 请求, 等对方同意 (⏳)
    var shareInv by remember { mutableStateOf(comm.shareInvite()) }                // 对方发了 [share data]: 等用户点 接受 / 拒绝
    var scenarioOn by remember { mutableStateOf(comm.scenarioOn()) }
    var scenarioAsk by remember { mutableStateOf(comm.scenarioAsking()) }
    var scenarioInv by remember { mutableStateOf(comm.scenarioInvite()) }
    var loveInv by remember { mutableStateOf(comm.loveInvite()) }                  // 对方告白了: 等用户点 接受 / 拒绝
    var coreadInv by remember { mutableStateOf(comm.coreadInvite()) }
    var coAlarmOn by remember { mutableStateOf(comm.coAlarmPid().isNotEmpty() && comm.coAlarmPid() == comm.pid) }
    var hasConsentRules by remember { mutableStateOf(comm.burstConsentRulesFor().isNotEmpty()) }
    var consentDlg by remember { mutableStateOf(false) }
    var attachMenu by remember { mutableStateOf(false) }
    var moreMenu by remember { mutableStateOf(false) }
    var ocrBusy by remember { mutableStateOf(false) }                          // 识别字体进行中
    val owner = comm.pid to comm.persona
    var pendingImage by remember(owner) { mutableStateOf<ByteArray?>(null) }
    var preparing by remember(owner) { mutableStateOf(false) }
    val imageScope = androidx.compose.runtime.key(owner) { rememberCoroutineScope() }
    var pickerOwner by remember { mutableStateOf(owner) }
    val pendingPreview = pendingImage?.let { data -> asyncImage(data) { decodePreviewImage(data) } }
    val ocrCtx = androidx.compose.ui.platform.LocalContext.current
    fun prepareImage(camera: File? = null, read: () -> ByteArray) {
        preparing = true
        imageScope.launch {
            try {
                pendingImage = withContext(Dispatchers.IO) { read() }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                core.toast(tr(e.message ?: if (camera == null) "打不开这张图片." else "拍照失败."), "warn")
            } finally { preparing = false }
        }.invokeOnCompletion { camera?.delete() }
    }
    // 🖼 识别字体: 选一张图片, 让模型读出上面的文字, 放进聊天框 (图片本身不会发出去, 也不会保存)
    val pickOcr = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        ocrBusy = true
        core.toast(tr("正在识别图片上的文字…"))
        Thread {
            var text = ""; var err = ""
            try { text = comm.ocrImage(loadModelImage(ocrCtx, uri)) }
            catch (e: com.obliphur.oit.ai.AiError) { err = e.message ?: "" }
            catch (e: Exception) { err = e.javaClass.simpleName }
            android.os.Handler(android.os.Looper.getMainLooper()).post {
                ocrBusy = false
                if (err.isNotEmpty()) core.toast(tr(err), "warn")
                else if (text.isBlank()) core.toast(tr("图片上没有识别到文字."), "warn")
                else { input = if (input.isBlank()) text else input + "\n" + text; core.toast(tr("文字已放进聊天框.")) }
            }
        }.apply { isDaemon = true }.start()
    }
    val pickChatImage = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        if (pickerOwner == owner) prepareImage { loadModelImage(ocrCtx, uri) }
    }
    var cameraPath by rememberSaveable { mutableStateOf<String?>(null) }
    val takePicture = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val file = cameraPath?.let { File(it) }
        cameraPath = null
        if (ok && file != null && file.isFile && pickerOwner == owner) prepareImage(file) { com.obliphur.oit.ai.modelBytes(file.readBytes(), Ai.OCR_MAX_BYTES) } else file?.delete()
    }
    fun openCamera() {
        try {
            val dir = File(context.cacheDir, "comm_camera").apply { mkdirs() }
            val file = File(dir, "camera-${UUID.randomUUID()}.jpg")
            val uri = androidx.core.content.FileProvider.getUriForFile(context, "${context.packageName}.files", file)
            pickerOwner = owner
            cameraPath = file.absolutePath
            takePicture.launch(uri)
        } catch (error: Exception) {
            cameraPath = null
            core.toast(tr(error.message ?: "无法打开相机."), "warn")
        }
    }
    val pickScore = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        val scoreOwner = comm.personaName()
        Thread {
            var imported = ""; var error = ""
            var staged: java.io.File? = null
            try {
                val name = ocrCtx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                    if (cursor.moveToFirst()) cursor.getString(0) else null
                } ?: "score.mscx"
                val size = ocrCtx.contentResolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use { cursor ->
                    if (cursor.moveToFirst()) cursor.getLong(0) else -1L
                } ?: -1L
                require(size <= 50L * 1024 * 1024) { "乐谱文件不存在或超过50 MiB" }
                val ext = name.substringAfterLast('.', "mscx").lowercase()
                require(ext in setOf("mscx", "mscz", "mxl", "musicxml", "xml")) { "仅支持 MuseScore 和 MusicXML 乐谱" }
                staged = java.io.File(ocrCtx.cacheDir, "music-score-import.$ext")
                ocrCtx.contentResolver.openInputStream(uri)?.use { input -> staged!!.outputStream().use { output -> input.copyTo(output) } }
                    ?: error("无法读取乐谱文件")
                imported = comm.importScore(staged!!, scoreOwner).optString("title")
            } catch (e: Exception) { error = e.message ?: e.javaClass.simpleName }
            finally { staged?.delete() }
            android.os.Handler(android.os.Looper.getMainLooper()).post {
                if (error.isNotEmpty()) core.toast(tr(error), "warn") else core.toast(tr("已加入曲库: {title}", "title" to imported))
            }
        }.apply { isDaemon = true }.start()
    }
    // 不跟着每秒一次的 LocalTick 重画 (整页每秒重画一遍会有卡顿感): 只在聊天记录 / 状态变了才刷新
    var ver by remember { mutableIntStateOf(comm.version) }
    var otherStatus by remember { mutableStateOf(comm.otherStatusDisplay().first) }
    var tensionText by remember { mutableStateOf(comm.tensionDisplay(core.settings.showTension)) }
    var otherStatusKind by remember { mutableStateOf(comm.otherStatusDisplay().second) }
    var voiceSession by remember { mutableStateOf(0) }
    var voiceAutoRunning by remember { mutableStateOf(false) }
    LaunchedEffect(lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
        var snapshotComm = -1
        var snapshotCore = -1L
        var snapshotMinute = -1L
        while (true) {
            if (comm.voice.state == "failed" && comm.voice.error.isNotEmpty()) { core.toast(tr(comm.voice.error), "warn"); comm.voice.error = "" }
            if ((comm.blocked().isNotEmpty() || !comm.voice.playAllowed()) && comm.voice.state in listOf("playing", "loading")) comm.voice.stop()
            if (!comm.voice.playAllowed() && voiceAutoRunning) { voiceSession++; voiceAutoRunning = false }
            if (comm.version != ver) ver = comm.version
            // 下面这些会列人设目录、读模板、重算日程 (很重): 只在沟通 / 核心状态变了或跨分钟时算一次.
            // 以前每 250ms 全算一遍, 聊天页开着就一直在主线程上跑这些.
            val coreVersion = OitApp.instance.version.value
            val minute = System.currentTimeMillis() / 60_000L
            if (comm.version != snapshotComm || coreVersion != snapshotCore || minute != snapshotMinute) {
                snapshotComm = comm.version
                snapshotCore = coreVersion
                snapshotMinute = minute
                if (coreadInv != comm.coreadInvite()) coreadInv = comm.coreadInvite()
                val (text, kind) = comm.otherStatusDisplay()
                if (text != otherStatus) otherStatus = text
                if (kind != otherStatusKind) otherStatusKind = kind
                comm.tensionDisplay(core.settings.showTension).let { if (it != tensionText) tensionText = it }
                if (core.jointAsk != jointAsk) jointAsk = core.jointAsk
                (comm.packageDraftLabel() to comm.jointStatusText()).let { if (it != jointLine) jointLine = it }
                (comm.jointInvite() != null).let { if (it != invite) invite = it }
                comm.shareOn().let { if (it != shareOn) shareOn = it }
                comm.shareAsking().let { if (it != shareAsk) shareAsk = it }
                comm.shiftAsking().let { if (it != shiftAsk) shiftAsk = it }
                comm.shareInvite().let { if (it != shareInv) shareInv = it }
                comm.scenarioOn().let { if (it != scenarioOn) scenarioOn = it }
                comm.scenarioAsking().let { if (it != scenarioAsk) scenarioAsk = it }
                comm.scenarioInvite().let { if (it != scenarioInv) scenarioInv = it }
                comm.loveInvite().let { if (it != loveInv) loveInv = it }
                (comm.coAlarmPid().isNotEmpty() && comm.coAlarmPid() == comm.pid).let { if (it != coAlarmOn) coAlarmOn = it }
                comm.burstConsentRulesFor().isNotEmpty().let { if (it != hasConsentRules) hasConsentRules = it }
            }
            kotlinx.coroutines.delay(250)
        }
        }
    }
    val msgs = remember(owner, ver) { comm.visible() }
    val title = remember(owner, ver) { comm.personaTitle(comm.personaName()) }
    val showAvatar = comm.showAvatar
    val mine = if (showAvatar) rememberAvatar(comm, "me", ver) else null
    val theirs = if (showAvatar) rememberAvatar(comm, "ai", ver) else null
    val myInitial = core.username.take(1).ifEmpty { "我" }
    val theirInitial = title.take(1).ifEmpty { "?" }
    val voiceEnabled = comm.voice.enabled
    val playMessage: (ChatMsg) -> Unit = remember(comm) {
        { m ->
            if (comm.blocked().isEmpty()) {
                if (comm.voice.playAllowed()) {
                    voiceSession++
                    comm.voice.play(comm.personaName(), m)
                } else core.toast(tr("仅可在空闲或休息期间播放语音."), "warn")
            }
        }
    }
    val chatKey = owner to comm.clearTsForVoice()
    val list = androidx.compose.runtime.key(chatKey) { rememberLazyListState() }
    val scrollScope = androidx.compose.runtime.key(chatKey) { rememberCoroutineScope() }
    var previous by remember(chatKey) { mutableStateOf(msgs) }
    var unread by remember(chatKey) { mutableStateOf(emptySet<Int>()) }
    var manualScroll by remember(chatKey) { mutableStateOf(false) }
    LaunchedEffect(list) {
        list.interactionSource.interactions.collect {
            if (it is androidx.compose.foundation.interaction.DragInteraction.Start) manualScroll = true
        }
    }
    LaunchedEffect(list) {
        snapshotFlow { list.firstVisibleItemIndex == 0 && list.firstVisibleItemScrollOffset == 0 }.collect {
            if (it) { unread = emptySet(); manualScroll = false }
        }
    }
    LaunchedEffect(chatKey) {
        comm.voice.stop()
        val session0 = voiceSession
        val name = comm.personaName()
        val clear0 = comm.clearTsForVoice()
        if (comm.voice.enabled && comm.voice.auto && comm.voice.playAllowed() && comm.blocked().isEmpty()) {
            voiceAutoRunning = true
            val queue = comm.voice.autoplay(name, comm.visible())
            try {
                for (m in queue) {
                    if (session0 != voiceSession || !comm.voice.enabled || !comm.voice.auto || !comm.voice.playAllowed() || comm.blocked().isNotEmpty() || clear0 != comm.clearTsForVoice()) break
                    if (comm.voice.played(name, m)) continue
                    val index = comm.visible().asReversed().indexOfFirst { it.uid == m.uid }
                    if (index < 0) continue
                    if (!manualScroll) list.scrollToItem(index)
                    comm.voice.play(name, m)
                    while (comm.voice.state in listOf("loading", "playing")) {
                        if (session0 != voiceSession) break
                        if (!comm.voice.enabled || !comm.voice.auto || !comm.voice.playAllowed() || comm.blocked().isNotEmpty() || clear0 != comm.clearTsForVoice()) { comm.voice.stop(); break }
                        kotlinx.coroutines.delay(100)
                    }
                    kotlinx.coroutines.delay((comm.voice.gap * 1000).toLong())
                }
            } finally { voiceAutoRunning = false }
        }
    }
    // 在倒排列表按稳定键重定位之前记录是否贴底。第 0 项可能是长气泡，不能只看索引。
    val wasAtBottom = remember(list, msgs) { list.firstVisibleItemIndex == 0 && list.firstVisibleItemScrollOffset == 0 }
    LaunchedEffect(list, msgs) {
        val old = previous
        previous = msgs
        if (old == msgs) return@LaunchedEffect
        if (wasAtBottom) {
            unread = emptySet()
            if (!voiceAutoRunning && msgs.isNotEmpty()) list.scrollToItem(0)
        } else {
            unread = chatUnread(old, msgs, unread)
        }
    }
    fun report(why: String) {
        core.toast(tr(why), "warn")
        if (comm.blocked().isEmpty() && (why == "还没有选人设" || "API" in why || "Base URL" in why || "模型" in why)) go(if (why == "还没有选人设") "settings:comm" else "settings:models")
    }

    Column(Modifier.fillMaxSize().imePadding().padding(horizontal = 12.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            // 聊天对象: 换了就换成那个对象自己的聊天记录 (各聊各的)
            var whoOpen by remember { mutableStateOf(false) }
            Box(Modifier.weight(1f)) {
                TextButton({ whoOpen = true }) { Text("▾  " + title.ifEmpty { "—" }, color = o.dim, fontSize = 14.sp) }
                androidx.compose.material3.DropdownMenu(whoOpen, { whoOpen = false }) {
                    for ((name, label) in comm.personaLabels()) androidx.compose.material3.DropdownMenuItem(
                        text = { Text(label, color = if (name == comm.personaName()) o.accent else o.text) },
                        onClick = { whoOpen = false; comm.set(persona = name) })
                }
            }
            // AI 配置: 每个聊天对象各选一份 (在 设置 → 模型 里建 / 改, 最多 10 份)
            var cfgOpen by remember { mutableStateOf(false) }
            Box {
                TextButton({ cfgOpen = true }) { Text("▾  " + comm.currentConfigName().ifEmpty { "—" }, color = o.dim, fontSize = 13.sp) }
                androidx.compose.material3.DropdownMenu(cfgOpen, { cfgOpen = false }) {
                    for (c in comm.configOptions()) androidx.compose.material3.DropdownMenuItem(
                        text = { Text(c.name, color = if (c.id == comm.currentConfig()) o.accent else o.text) },
                        onClick = { cfgOpen = false; comm.setConfig(c.id) })
                }
            }

        }
        // 对方现在在做什么 (按人设日程; 没有选人设时不显示): 小圆点的颜色跟着状态变
        if (otherStatus.isNotEmpty()) Row(Modifier.padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(8.dp).clip(CircleShape).background(
                Color(android.graphics.Color.parseColor(Comm.STATUS_COLORS[otherStatusKind] ?: "#9E9E9E"))))
            Text(otherStatus, color = o.dim, fontSize = 12.sp, modifier = Modifier.padding(start = 6.dp))
        }
        if (tensionText.isNotEmpty()) Text(tensionText, color = o.dim, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 4.dp))
        // 倒排 + 上下各留一点空白: 第一条 / 最后一条也能再滑过去一些, 新消息总是贴着底部
        Box(Modifier.weight(1f).fillMaxWidth()) {
            LazyColumn(Modifier.fillMaxSize(), state = list, reverseLayout = true,
                contentPadding = androidx.compose.foundation.layout.PaddingValues(vertical = 64.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(msgs.size, key = { index ->
                    val m = msgs[msgs.lastIndex - index]
                    "${owner.first}:${m.id}:${m.uid}"
                }) { index ->
                    val m = msgs[msgs.lastIndex - index]
                    val me = m.role == "me"
                    val prev = msgs.getOrNull(msgs.lastIndex - index - 1)
                    val curDate = m.at.take(10).takeIf { it.length == 10 && it[4] == '-' } ?: ""
                    val prevDate = prev?.at?.take(10)?.takeIf { it.length == 10 && it[4] == '-' } ?: ""
                    val followup = prev != null && prev.role == m.role && m.at.isNotBlank() &&
                        prev.at.take(16) == m.at.take(16) && m.bubbleTime()?.let { now ->
                            prev.bubbleTime()?.withSecond(0)?.withNano(0) == now.withSecond(0).withNano(0)
                        } == true
                    val personaRing = if (!me && o.isSerene) o.personaColor(comm.personaName()) else null
                    Column(Modifier.fillMaxWidth()) {
                        if (o.isSerene && curDate.isNotEmpty() && curDate != prevDate) {
                            Row(
                                Modifier.fillMaxWidth().padding(vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Box(Modifier.weight(1f).height(1.dp).background(o.hairline()))
                                Text(curDate, color = o.dim, fontSize = 11.5.sp, style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"))
                                Box(Modifier.weight(1f).height(1.dp).background(o.hairline()))
                            }
                        }
                        Bubble(m, m.at, m.ts, m.shown, if (me) mine else theirs, if (me) myInitial else theirInitial,
                            if (!me && voiceEnabled) playMessage else null, followup, personaRing)
                    }
                }
            }
            if (unread.isNotEmpty()) AccentButton("↓ ${unread.size}条新消息",
                modifier = Modifier.align(Alignment.BottomEnd).padding(8.dp)) {
                val index = msgs.asReversed().indexOfFirst { it.id == unread.first() }
                if (index >= 0) scrollScope.launch {
                    list.scrollToItem(index)
                    unread = emptySet()
                }
            }
        }
        val blocked = comm.blocked()
        if (blocked.isNotEmpty() || comm.error.isNotEmpty()) Text(blocked.ifEmpty { tr(comm.error) }, color = o.danger, fontSize = 12.sp,
            modifier = Modifier.padding(top = 4.dp))
        if (comm.pcHandoverPending()) Text(tr("正在转交电脑回复…"), color = o.dim, fontSize = 12.sp,
            modifier = Modifier.padding(top = 4.dp))
        val tight = androidx.compose.foundation.layout.PaddingValues(horizontal = 8.dp, vertical = 0.dp)
        // 工具栏收拢为 5 个高频入口；低频项归入「附件」与「更多」。
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
            TextButton({
                if (scenarioOn) comm.setScenario(false)
                else if (scenarioAsk) comm.scenarioCancel()
                else comm.toggleRequestDraft("scenario")
                scenarioOn = comm.scenarioOn(); scenarioAsk = comm.scenarioAsking()
            }, contentPadding = tight) {
                Text(if (scenarioOn) tr("🎭 情景中") else if (scenarioAsk) tr("⏳ 取消申请") else tr("📱 情景"),
                    color = if (scenarioOn || scenarioAsk) o.accent else o.text, fontSize = 13.sp)
            }
            TextButton({ core.jointPickStart() }, contentPadding = tight) {
                Text(tr("🤝 联合"), color = o.text, fontSize = 13.sp)
            }
            Box {
                TextButton({ attachMenu = true }, contentPadding = tight) {
                    Text(if (ocrBusy) tr("＋ 处理中…") else tr("＋ 附件"), color = o.text, fontSize = 13.sp)
                }
                DropdownMenu(attachMenu, { attachMenu = false }) {
                    DropdownMenuItem(text = { Text(tr("📎 发送图片"), color = o.text) }, onClick = {
                        attachMenu = false
                        if (!ocrBusy && !preparing) { pickerOwner = owner; pickChatImage.launch("image/*") }
                    })
                    DropdownMenuItem(text = { Text(tr("📷 拍照"), color = o.text) }, onClick = {
                        attachMenu = false
                        if (!preparing) openCamera()
                    })
                    DropdownMenuItem(text = { Text(if (ocrBusy) tr("🖼 识字中…") else tr("🖼 独立识字"), color = o.text) }, onClick = {
                        attachMenu = false
                        if (!ocrBusy) pickOcr.launch("image/*")
                    })
                    DropdownMenuItem(text = { Text(tr("🎼 乐谱文件"), color = o.text) }, onClick = {
                        attachMenu = false
                        pickScore.launch(arrayOf("*/*"))
                    })
                    DropdownMenuItem(text = { Text(tr("🎹 乐曲分析"), color = o.text) }, onClick = {
                        attachMenu = false
                        musicReview = true
                    })
                    DropdownMenuItem(text = { Text(tr("📚 阅读 / 共读"), color = o.text) }, onClick = {
                        attachMenu = false
                        readingChoice = true
                    })
                }
            }
            Box {
                TextButton({ moreMenu = true }, contentPadding = tight) {
                    Text(tr("⋯ 更多"), color = o.text, fontSize = 13.sp)
                }
                DropdownMenu(moreMenu, { moreMenu = false }) {
                    DropdownMenuItem(text = { Text(if (coAlarmOn) tr("⏰ 共时闹钟（开）") else tr("⏲ 共时闹钟"), color = if (coAlarmOn) o.accent else o.text) }, onClick = {
                        moreMenu = false
                        coAlarm = true
                    })
                    DropdownMenuItem(text = { Text(if (shiftAsk) tr("⏳ 取消起点平移申请") else tr("🕰 起点平移"), color = if (shiftAsk) o.accent else o.text) }, onClick = {
                        moreMenu = false
                        if (shiftAsk) { comm.shiftCancel(); shiftAsk = comm.shiftAsking() }
                        else if (comm.pid.isEmpty()) core.toast(tr("先选一个聊天对象."), "warn")
                        else if (comm.shiftStart() == null) core.toast(tr("这个人设没有日程文件, 不能平移起点"), "warn")
                        else if (comm.shiftRange() == null) core.toast(tr("起点平移模板格式错误"), "warn")
                        else shiftDlg = true
                    })
                    DropdownMenuItem(text = { Text(if (shareOn) tr("👀 停止分享数据") else if (shareAsk) tr("⏳ 取消分享申请") else tr("🙈 分享数据"), color = if (shareOn || shareAsk) o.accent else o.text) }, onClick = {
                        moreMenu = false
                        val why = if (shareOn || shareAsk) comm.shareEnable(false) else comm.toggleRequestDraft("share")
                        if (why.isNotEmpty()) core.toast(tr(why), "warn")
                        shareOn = comm.shareOn(); shareAsk = comm.shareAsking()
                    })
                    if (hasConsentRules) {
                        DropdownMenuItem(text = { Text(tr("🛡 同意声明"), color = o.text) }, onClick = {
                            moreMenu = false
                            consentDlg = true
                        })
                    }
                    DropdownMenuItem(text = { Text(tr("❓ 帮助"), color = o.text) }, onClick = {
                        moreMenu = false
                        help = true
                    })
                    DropdownMenuItem(text = { Text(tr("清空会话"), color = o.danger) },
                        enabled = comm.pid.isNotBlank(), onClick = { moreMenu = false; askClear = true })
                }
            }
            TextButton({ comm.setMuted(!comm.isMuted()) }, contentPadding = tight) {
                Text(if (comm.isMuted()) "🔕" else "🔔", fontSize = 17.sp)
            }
        }
        // 仅在存在进行中状态时显示情境化状态条。
        if (coAlarmOn || shiftAsk || shareOn || shareAsk) Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(bottom = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (coAlarmOn) {
                Text(
                    tr("⏰ 共时闹钟"),
                    color = o.accent, fontSize = 11.sp, fontWeight = FontWeight.Medium,
                    modifier = Modifier.background(o.card, RoundedCornerShape(12.dp))
                        .border(1.dp, o.accent.copy(alpha = 0.45f), RoundedCornerShape(12.dp))
                        .clickable { coAlarm = true }
                        .padding(horizontal = 10.dp, vertical = 3.dp),
                )
            }
            if (shiftAsk) {
                Text(
                    tr("⏳ 起点平移待回复 · 取消"),
                    color = o.accent, fontSize = 11.sp, fontWeight = FontWeight.Medium,
                    modifier = Modifier.background(o.card, RoundedCornerShape(12.dp))
                        .border(1.dp, o.accent.copy(alpha = 0.45f), RoundedCornerShape(12.dp))
                        .clickable { comm.shiftCancel(); shiftAsk = comm.shiftAsking() }
                        .padding(horizontal = 10.dp, vertical = 3.dp),
                )
            }
            if (shareOn || shareAsk) {
                Text(
                    if (shareOn) tr("👀 共享数据中 · 停止") else tr("⏳ 共享数据待回复 · 取消"),
                    color = o.accent, fontSize = 11.sp, fontWeight = FontWeight.Medium,
                    modifier = Modifier.background(o.card, RoundedCornerShape(12.dp))
                        .border(1.dp, o.accent.copy(alpha = 0.45f), RoundedCornerShape(12.dp))
                        .clickable {
                            comm.shareEnable(false).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") }
                            shareOn = comm.shareOn(); shareAsk = comm.shareAsking()
                        }
                        .padding(horizontal = 10.dp, vertical = 3.dp),
                )
            }
        }
        if (shareInv) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.padding(start = 8.dp)) {
            Text(tr("{name} 想看你们的数据", "name" to comm.aiName()), color = o.accent, fontSize = 12.sp)
            AccentButton(tr("接受")) { comm.shareRespond(true).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") } }
            TextButton({ comm.shareRespond(false).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") } }) { Text(tr("拒绝"), color = o.dim) }
        }
        if (scenarioInv) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.padding(start = 8.dp)) {
            Text(tr("🎭 {name} 想开启情景模拟", "name" to comm.aiName()), color = o.accent, fontSize = 12.sp)
            AccentButton(tr("接受")) { comm.scenarioRespond(true).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") }; scenarioOn = comm.scenarioOn(); scenarioInv = comm.scenarioInvite() }
            TextButton({ comm.scenarioRespond(false).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") }; scenarioInv = comm.scenarioInvite() }) { Text(tr("拒绝"), color = o.dim) }
        }
        if (coreadInv) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.padding(start = 8.dp)) {
            Text(tr("📚 ${comm.aiName()} 想和你共同阅读"), color = o.accent, fontSize = 12.sp)
            AccentButton(tr("接受")) {
                comm.coreadRespond(true).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") }
                coreadInv = comm.coreadInvite()
                if (comm.coreadUrl.isNotBlank()) openCoread()
            }
            TextButton({ comm.coreadRespond(false).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") }; coreadInv = comm.coreadInvite() }) {
                Text(tr("拒绝"), color = o.dim)
            }
        }
        if (loveInv) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.padding(start = 8.dp)) {
            Text(tr("{name} 向你告白", "name" to comm.aiName()), color = o.accent, fontSize = 12.sp)
            AccentButton(tr("接受")) { comm.loveRespond(true).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") } }
            TextButton({ comm.loveRespond(false).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") } }) { Text(tr("拒绝"), color = o.dim) }
        }
        // 选好、还没发出去的联合行动 / share data / coread 附件, 或发出去之后的进展
        if (jointLine.first.isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically) {
            Text(jointLine.first, color = o.accent, fontSize = 12.sp, modifier = Modifier.weight(1f, false).padding(start = 8.dp))
            TextButton({ comm.clearPackageDrafts() }, contentPadding = tight) { Text("✕", color = o.dim, fontSize = 14.sp) }
        } else if (jointLine.second.isNotEmpty())
            Text(jointLine.second, color = o.dim, fontSize = 12.sp, modifier = Modifier.padding(start = 8.dp))
        if (invite) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.padding(start = 8.dp)) {
            AccentButton(tr("接受")) { comm.jointRespond(true).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") } }
            TextButton({ comm.jointRespond(false).let { if (it.isNotEmpty()) core.toast(tr(it), "warn") } }) { Text(tr("拒绝"), color = o.dim) }
        }
        if (pendingImage != null) Row(verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(start = 8.dp, bottom = 4.dp)) {
            if (pendingPreview != null) androidx.compose.foundation.Image(pendingPreview, tr("待发送图片预览"),
                Modifier.size(96.dp, 72.dp).clip(RoundedCornerShape(4.dp)).border(1.dp, o.border, RoundedCornerShape(4.dp)),
                contentScale = ContentScale.Fit)
            else Text("📎", color = o.dim)
            TextButton({ pendingImage = null }, enabled = !preparing, contentPadding = tight) { Text("✕", color = o.dim, fontSize = 16.sp) }
        }
        Row(Modifier.fillMaxWidth().padding(bottom = 8.dp), verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(input, { input = it }, modifier = Modifier.weight(1f), maxLines = 4, enabled = blocked.isEmpty())
            AccentButton(tr("发送"), enabled = blocked.isEmpty() && !preparing) {
                val why = pendingImage?.let { comm.sendImage(it, input) } ?: comm.send(input)
                if (why.isEmpty()) { input = ""; pendingImage = null } else if (why != "empty") report(why)
            }
        }
    }
    if (readingSession) Dialog(onDismissRequest = {}) {
        Column(Modifier.fillMaxWidth().background(o.card, RoundedCornerShape(18.dp)).padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text(tr("正在共读，请在阅读网页里的聊天框继续沟通。"), color = o.text)
            TextButton({
                val url = comm.coreadUrl
                val key = comm.coreadAccessKey
                val sid = readingSessionId
                Thread {
                    runCatching {
                        val connection = java.net.URL("${url.trimEnd('/')}/v1/oit-chat/end").openConnection() as java.net.HttpURLConnection
                        connection.connectTimeout = 5_000
                        connection.readTimeout = 5_000
                        connection.requestMethod = "POST"; connection.doOutput = true
                        connection.setRequestProperty("Content-Type", "application/json")
                        connection.setRequestProperty("x-coread-key", key)
                        connection.outputStream.use {
                            it.write(org.json.JSONObject().put("session_id", sid).toString().toByteArray())
                        }
                        connection.inputStream.close(); connection.disconnect()
                    }
                }.apply { isDaemon = true }.start()
                readingSession = false; comm.readingMode = false; comm.coreadSessionId = ""; readingSessionId = ""
            }) { Text(tr("结束阅读并恢复沟通"), color = o.accent) }
        }
    }
    if (help) HelpDialog { help = false }
    if (readingChoice) AlertDialog(onDismissRequest = { readingChoice = false }, containerColor = o.bg,
        title = { Text(tr("阅读")) },
        text = {
            Column {
                TextButton({ readingChoice = false; openCoread(false) }) { Text(tr("自己阅读"), color = o.accent) }
                TextButton({
                    readingChoice = false
                    comm.toggleRequestDraft("coread").let { if (it.isNotEmpty()) core.toast(tr(it), "warn") }
                }) { Text(tr("📚 发起 coread"), color = o.accent) }
            }
        },
        confirmButton = { TextButton({ readingChoice = false }) { Text(tr("取消"), color = o.dim) } })
    if (musicReview) MusicReviewDialog(comm) { musicReview = false }
    if (coAlarm) CoAlarmDialog { coAlarm = false }
    if (shiftDlg) ShiftDialog(comm.shiftStart() ?: CommShift.LO, comm.shiftRange() ?: (0 to 1439), { shiftDlg = false }) { minutes ->
        val why = comm.shiftRequest(minutes)
        if (why.isEmpty()) { shiftDlg = false; shiftAsk = comm.shiftAsking(); core.toast(tr("已向 {name} 提出请求, 等待回复", "name" to comm.aiName())) } else core.toast(tr(why), "warn")
    }
    jointAsk?.let { terms -> JointTimeDialog(terms, { core.jointAsk = null; jointAsk = null }) { start ->
        val why = comm.setJointDraft(terms, start)
        if (why.isEmpty()) { core.jointAsk = null; jointAsk = null } else core.toast(tr(why), "warn")
    } }
    if (askClear) Confirm(tr("清空"), "清空这个角色的聊天、归档和相关记忆？此操作会同步到其他设备。", true, { askClear = false }) { comm.clear() }
    if (consentDlg) {
        val items = comm.burstConsentItemsFor()
        if (items.isNotEmpty()) {
            BurstConsentDialog(
                name = comm.aiName(),
                items = items,
                current = comm.burstConsentState(),
                onDismiss = { consentDlg = false },
                onConfirm = { choices ->
                    comm.submitBurstConsent(choices)
                    hasConsentRules = comm.burstConsentRulesFor().isNotEmpty()
                    consentDlg = false
                },
            )
        } else {
            consentDlg = false
        }
    }
}

@Composable
private fun BurstConsentDialog(
    name: String,
    items: LinkedHashMap<String, com.obliphur.oit.core.CommRules.ConsentRule>,
    current: Map<String, Boolean>,
    onDismiss: () -> Unit,
    onConfirm: (Map<String, Boolean>) -> Unit,
) {
    val o = LocalOit.current
    val l3Bg = if (o.dark) Color(0xFF1D2836) else Color(0xFFEAF2FC)
    val l2Bg = if (o.dark) Color(0xFF1D3826) else Color(0xFFE8F5E9)
    val l4Bg = if (o.dark) Color(0xFF381E25) else Color(0xFFFCECEF)
    val l45Bg = if (o.dark) Color(0xFF301C3D) else Color(0xFFF5EBFC)
    val l3Badge = if (o.dark) Color(0xFF93C5FD) else Color(0xFF1D4ED8)
    val l2Badge = if (o.dark) Color(0xFF86EFAC) else Color(0xFF15803D)
    val l4Badge = if (o.dark) Color(0xFFFDA4AF) else Color(0xFFBE123C)
    val l45Badge = if (o.dark) Color(0xFFD8B4FE) else Color(0xFF7E22CE)
    val states = remember(items, current) {
        mutableStateOf(items.keys.associateWith { current[it] == true })
    }
    val intro = tr("管理 {name} 的同意声明。勾选表示你希望对方依据当前人设实施对应内容，而不只是允许；取消勾选即撤回，后续回复将停止使用该项内容。", "name" to name)
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = o.bg,
        title = { Text(tr("同意声明")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(intro, color = o.text, fontSize = 13.sp)
                Text(
                    tr("提示：勾选表示你希望对方依据当前人设实施对应内容，而不只是允许；未勾选项目不会使用，已勾选项目仍受人设、关系与其他边界约束。"),
                    color = o.dim, fontSize = 12.sp,
                )
                items.forEach { (cid, rule) ->
                    val checked = states.value[cid] == true
                    val rowBg = when {
                        rule.level >= 4.5 -> l45Bg
                        rule.level >= 4.0 -> l4Bg
                        rule.level >= 3.0 -> l3Bg
                        rule.level >= 2.0 -> l2Bg
                        else -> l3Bg
                    }
                    val badgeColor = when {
                        rule.level >= 4.5 -> l45Badge
                        rule.level >= 4.0 -> l4Badge
                        rule.level >= 3.0 -> l3Badge
                        rule.level >= 2.0 -> l2Badge
                        else -> l3Badge
                    }
                    val badgeText = when {
                        rule.level >= 4.5 -> "4.5级"
                        rule.level >= 4.0 -> "4级"
                        rule.level >= 3.0 -> "3级"
                        rule.level >= 2.0 -> "2级"
                        else -> "3级"
                    }
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(rowBg)
                            .clickable { states.value = states.value + (cid to !checked) }
                            .padding(end = 10.dp, top = 2.dp, bottom = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(checked = checked, onCheckedChange = { states.value = states.value + (cid to it) })
                        Text(rule.label, color = o.text, fontSize = 13.sp, modifier = Modifier.weight(1f))
                        Text(
                            tr(badgeText),
                            color = badgeColor,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(start = 6.dp),
                        )
                    }
                }
            }
        },
        dismissButton = {
            Row {
                TextButton({ states.value = items.keys.associateWith { true } }) { Text(tr("全选"), color = o.accent) }
                TextButton(onDismiss) { Text(tr("取消"), color = o.dim) }
            }
        },
        confirmButton = {
            TextButton({ onConfirm(states.value) }) { Text(tr("确定"), color = o.accent) }
        },
    )
}

/** ❓ 帮助: 沟通页上每个小按钮是干什么的, 还有"无言为真"会禁止沟通的提醒. */
/** 识别字体用的图片: 够小又是 PNG / JPG / WEBP / GIF 的原样用; 太大或者格式不认 (BMP / HEIC …) 的解码后缩小, 重新压成 JPEG. */
internal fun loadModelImage(ctx: android.content.Context, uri: android.net.Uri, maxBytes: Int = Ai.OCR_MAX_BYTES): ByteArray {
    val raw = ctx.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: throw com.obliphur.oit.ai.AiError("format", "打不开这张图片.")
    return com.obliphur.oit.ai.modelBytes(raw, maxBytes)
}

internal fun decodePreviewImage(data: ByteArray): androidx.compose.ui.graphics.ImageBitmap? {
    val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
    android.graphics.BitmapFactory.decodeByteArray(data, 0, data.size, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / sample > 480) sample *= 2
    val decoded = android.graphics.BitmapFactory.decodeByteArray(data, 0, data.size,
        android.graphics.BitmapFactory.Options().apply { inSampleSize = sample }) ?: return null
    val orientation = runCatching {
        ExifInterface(ByteArrayInputStream(data)).getAttributeInt(
            ExifInterface.TAG_ORIENTATION,
            ExifInterface.ORIENTATION_NORMAL,
        )
    }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)
    val matrix = Matrix().apply {
        when (orientation) {
            ExifInterface.ORIENTATION_ROTATE_90 -> postRotate(90f)
            ExifInterface.ORIENTATION_ROTATE_180 -> postRotate(180f)
            ExifInterface.ORIENTATION_ROTATE_270 -> postRotate(270f)
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> preScale(-1f, 1f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> preScale(1f, -1f)
            ExifInterface.ORIENTATION_TRANSPOSE -> { postRotate(90f); preScale(-1f, 1f) }
            ExifInterface.ORIENTATION_TRANSVERSE -> { postRotate(270f); preScale(-1f, 1f) }
            else -> return decoded.asImageBitmap()
        }
    }
    val rotated = runCatching {
        android.graphics.Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, matrix, true)
    }.getOrElse { return decoded.asImageBitmap() }
    if (rotated !== decoded) decoded.recycle()
    return rotated.asImageBitmap()
}

@Composable
private fun HelpDialog(onDismiss: () -> Unit) {
    val o = LocalOit.current
    val rows = listOf(
        Triple("❓", tr("帮助"), tr("打开这个说明.")),
        Triple("↔", tr("反话标记"), tr("你或角色可在一条消息正文开头或结尾加独立的 irony，系统会隐藏标记，正文不按字面理解而由语境判断实际含义；含义不一定与字面相反，也不限于表示同意。它不会撤回或修改任何同意声明。")),
        Triple("📚", tr("阅读"), tr("选择「自己阅读」可独自打开书库；选择「发起 coread」会作为附件加入待发送内容，随下一条消息发送，待对方明确同意后才打开共读室。共读期间请在阅读网页聊天，结束后恢复沟通。手机需连接 Windows 的阅读服务。")),
        Triple("🛡", tr("同意声明"), tr("位于「⋯ 更多」，仅在当前人设有同意声明时显示。勾选表示你希望对方依据人设实施对应内容，而不只是允许；未勾选项目不会使用。你可以随时逐项撤回。")),
        Triple("💬", tr("说教"), tr("你可以请求对方针对现实中想改变的状态、行为、习惯或语言进行说教，分条分析问题与解决方案。")),
        Triple("📱 / 🎭", tr("聊天模式"), tr("工具栏的「情景」按钮用于情景模拟。开启情景模拟采用申请制（把申请作为附件随下一条消息发出，或点「接受」同意对方申请），开启后显示「情景中」，双方均可随时结束。模式按聊天对象保存。")),
        Triple("👀 / 🙈", tr("分享数据"), tr("位于「⋯ 更多」。把请求作为附件加入待发送内容，同意后才打开；开启后在状态栏显示并可随时停止，去别的页面时对方会收到那一页上你们的数据，回到沟通自动关闭。")),
        Triple("🔔 / 🔕", tr("主动发起"), tr("🔔 = 允许这个对象主动找你, 🔕 = 禁止.")),
        Triple("⏰ / ⏲", tr("共时闹钟"), tr("位于「⋯ 更多」。闹钟跟随这个对象的起床时间，响铃的设备手动选，一次只能有一个对象；开启后会在状态栏提示。")),
        Triple("🕰", tr("起点平移"), tr("位于「⋯ 更多」。请求对方平移日程起点，允许范围由人设模板决定，同意后明天起生效。")),
        Triple("🖼", tr("识别字体"), tr("位于「＋ 附件」。选一张图片把文字读出放进聊天框；也可选择「发送图片」把图片发给聊天 AI。")),
        Triple("📷", tr("拍照"), tr("位于「＋ 附件」。打开系统相机拍照，预览后发送。")),
        Triple("🧾", tr("解答图片"), tr("开启设置中的解答图片模式后, 数学、物理、化学子代理的解答会由聊天 AI 风格化, 再生成一张可滑动长图.")),
        Triple("🤝", tr("联合行动"), tr("邀请对方一起做一次合约: 在合约页选词条, 输入开始时间; 对方回 [Yes] 就按约开始. 有日程的人设会按自己的日程接续和结转剩余休息。")),
    )
    val half = (rows.size + 1) / 2                                    // 左栏先排满, 剩下的放第二栏
    @Composable
    fun Cell(r: Triple<String, String, String>) {
        Column(Modifier.padding(bottom = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(r.first, color = o.text, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                Text(r.second, color = o.text, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.padding(start = 6.dp))
            }
            Text(r.third, color = o.dim, fontSize = 12.sp)
        }
    }
    AlertDialog(onDismissRequest = onDismiss, containerColor = o.bg, title = { Text(tr("帮助")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Row(Modifier.fillMaxWidth()) {
                    Column(Modifier.weight(1f).padding(end = 8.dp)) { for (r in rows.take(half)) Cell(r) }
                    Column(Modifier.weight(1f)) { for (r in rows.drop(half)) Cell(r) }
                }
                Text("⚠  " + tr("特别提醒: 「无言为真」生效时无法使用「沟通」."),
                    color = o.danger, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.padding(top = 4.dp))
            }
        },
        confirmButton = { TextButton(onDismiss) { Text(tr("知道了"), color = o.accent) } })
}

/** 🕰 起点平移：范围由人设模板声明，确定后向对方提出请求。 */
@Composable
private fun ShiftDialog(cur: Int, bounds: Pair<Int, Int>, onCancel: () -> Unit, onOk: (Int) -> Unit) {
    val o = LocalOit.current
    var text by remember { mutableStateOf(CommShift.hm(cur).let { if (it.length < 5) "0$it" else it }) }
    fun parse(): Int? {
        val m = Regex("\\s*(\\d{1,2})\\s*[:：]?\\s*(\\d{2})\\s*").matchEntire(text) ?: return null
        val h = m.groupValues[1].toInt()
        val mi = m.groupValues[2].toInt()
        return if (h > 23 || mi > 59) null else h * 60 + mi
    }
    val v = parse()
    AlertDialog(onDismissRequest = onCancel, containerColor = o.bg, title = { Text(tr("起点平移")) },
        text = {
            Column {
                Text(tr("请求对方把日程的起点平移到新的时刻 ({lo} - {hi}). 对方同意后明天起生效, 今天的日程不变; " +
                    "只记在 OIT 里, 不会修改人设文件. 对方可以拒绝.", "lo" to CommShift.hm(bounds.first), "hi" to CommShift.hm(bounds.second)), color = o.dim, fontSize = 12.sp)
                Text(tr("明天的起点: {t}", "t" to CommShift.hm(cur)), color = o.text, modifier = Modifier.padding(top = 10.dp))
                OutlinedTextField(text, { text = it.take(8) }, singleLine = true, modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                if (v == null) Text(tr("请输入 时:分, 例如 14:30"), color = o.danger, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
                else if ((v - cur) % Cfg.COMM_SHIFT_STEP_MINUTES != 0)
                    Text(tr("起点平移必须以 {minutes} 分钟为间隔", "minutes" to Cfg.COMM_SHIFT_STEP_MINUTES), color = o.danger, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
            }
        },
        dismissButton = { TextButton(onCancel) { Text(tr("取消"), color = o.dim) } },
        confirmButton = { TextButton({ v?.let(onOk) }, enabled = v != null && (v - cur) % Cfg.COMM_SHIFT_STEP_MINUTES == 0) { Text(tr("请求"), color = o.accent) } })
}

/** 合约页点了"确定选择"之后: 输入开始时间 (时:分, 已经过了的算明天), 下面实时算出结束时间; 确定后打包成联合行动, 随下一条消息发出. */
@Composable
private fun JointTimeDialog(terms: List<String>, onCancel: () -> Unit, onOk: (java.time.LocalDateTime) -> Unit) {
    val o = LocalOit.current
    val dur = com.obliphur.oit.core.Contract.durationOf(com.obliphur.oit.core.Contract.clean(terms, prereq = true)).toLong()
    var text by remember { mutableStateOf(java.time.LocalDateTime.now().plusMinutes(30).let { "%02d:%02d".format(it.hour, it.minute) }) }
    fun parse(): java.time.LocalDateTime? {
        val m = Regex("\\s*(\\d{1,2})\\s*[:：]?\\s*(\\d{2})\\s*").matchEntire(text) ?: return null
        val h = m.groupValues[1].toInt()
        val mi = m.groupValues[2].toInt()
        if (h > 23 || mi > 59) return null
        val n = java.time.LocalDateTime.now()
        val start = n.withHour(h).withMinute(mi).withSecond(0).withNano(0)
        return if (start.isAfter(n)) start else start.plusDays(1)
    }
    val start = parse()
    AlertDialog(onDismissRequest = onCancel, containerColor = o.bg, title = { Text(tr("联合行动")) },
        text = {
            Column {
                Text(tr("合约开始时间 (时:分)"), color = o.text, fontWeight = FontWeight.Bold)
                OutlinedTextField(text, { text = it.take(8) }, singleLine = true, modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                if (start == null) Text(tr("请输入 时:分, 例如 14:30"), color = o.danger, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
                else {
                    val end = start.plusSeconds(dur)
                    val day = if (start.toLocalDate() == java.time.LocalDate.now()) "" else tr("(明天)") + " "
                    Text(tr("预计 {a} - {b} (合约时长 {d})", "a" to day + "%02d:%02d".format(start.hour, start.minute),
                        "b" to "%02d:%02d".format(end.hour, end.minute), "d" to com.obliphur.oit.core.fmtHm(dur.toDouble())),
                        color = o.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
                }
            }
        },
        dismissButton = { TextButton(onCancel) { Text(tr("取消"), color = o.dim) } },
        confirmButton = { TextButton({ start?.let(onOk) }) { Text(tr("确定"), color = o.accent) } })
}

@Composable
private fun Bubble(m: ChatMsg, at: String, ts: Long, shown: Long, avatar: AvatarImage?, initial: String, play: ((ChatMsg) -> Unit)?, followup: Boolean, ringColor: Color? = null) {
    val o = LocalOit.current
    val mine = m.role == "me"
    val when_ = remember(at, ts, shown, mine) {
        m.bubbleTime()?.let { "%02d:%02d".format(it.hour, it.minute) } ?: ""
    }
    val bubbleShape = if (o.isSerene) {
        if (mine) RoundedCornerShape(
            topStart = OitRadii.md, topEnd = OitRadii.xs,
            bottomEnd = if (followup) OitRadii.xs else OitRadii.md, bottomStart = OitRadii.md,
        ) else RoundedCornerShape(
            topStart = OitRadii.xs, topEnd = OitRadii.md,
            bottomEnd = OitRadii.md, bottomStart = if (followup) OitRadii.xs else OitRadii.md,
        )
    } else RoundedCornerShape(12.dp)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start,
        verticalAlignment = Alignment.Top) {
        if (avatar != null && !mine) if (followup) Box(Modifier.width(34.dp)) else Avatar(avatar, false, initial, 34, ringColor)
        Column(Modifier.widthIn(max = 280.dp).padding(horizontal = 6.dp), horizontalAlignment = if (mine) Alignment.End else Alignment.Start) {
            Column(
                modifier = Modifier
                    .background(if (mine) o.accent else o.card, bubbleShape)
                    .then(if (mine) Modifier else Modifier.border(1.dp, o.hairline(), bubbleShape))) {
                SelectionContainer {
                    VisualReply(m.text, enabled = !mine) {
                        Text(it, color = if (mine) o.onAccent else o.text, fontSize = 15.sp, lineHeight = 23.sp,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 9.dp))
                    }
                }
                if (play != null) Text("▶", color = o.dim, fontSize = 14.sp,
                    modifier = Modifier.align(Alignment.Start)
                        .clickable(onClickLabel = tr("播放语音"), role = androidx.compose.ui.semantics.Role.Button) {
                            play(m)
                        }.padding(start = 6.dp, end = 6.dp, bottom = 3.dp))
            }
            if (!followup) Text(when_, color = o.dim, fontSize = 11.sp, style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"))
        }
        if (avatar != null && mine) if (followup) Box(Modifier.width(34.dp)) else Avatar(avatar, true, initial, 34)
    }
}

// 图片状态归当前页面所有；换人设或源文件后，旧任务不能回填新状态。
@Composable
private fun asyncImage(source: Any, decode: () -> ImageBitmap?): ImageBitmap? {
    var result by remember(source) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(source) {
        result = withContext(Dispatchers.IO) { runCatching { decode() }.getOrNull() }
    }
    return result
}

private data class AvatarSource(val file: File, val modified: Long, val length: Long)
private data class AvatarImage(val source: AvatarSource?, val image: ImageBitmap?)

private fun decodeAvatar(file: File, limit: Int): ImageBitmap? {
    val options = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
    android.graphics.BitmapFactory.decodeFile(file.path, options)
    if (options.outWidth <= 0 || options.outHeight <= 0) return null
    options.inJustDecodeBounds = false
    options.inSampleSize = 1
    while (maxOf(options.outWidth, options.outHeight) / options.inSampleSize > limit) options.inSampleSize *= 2
    return android.graphics.BitmapFactory.decodeFile(file.path, options)?.asImageBitmap()
}

// 每个角色只探测一次文件变动，普通消息刷新不重新解码。
@Composable
private fun rememberAvatar(comm: Comm, who: String, version: Int, revision: Int = 0): AvatarImage {
    val pid = comm.pid
    val persona = comm.persona
    return androidx.compose.runtime.key(pid, persona, who, revision) {
        var source by remember { mutableStateOf<AvatarSource?>(null) }
        LaunchedEffect(version) {
            val next = withContext(Dispatchers.IO) {
                comm.avatarPath(who)?.let { AvatarSource(it, it.lastModified(), it.length()) }
            }
            if (comm.pid == pid && comm.persona == persona) source = next
        }
        val current = source
        val image = current?.let { asyncImage(it) { decodeAvatar(it.file, 192) } }
        remember(current, image) { AvatarImage(current, image) }
    }
}

/** 头像: 选过图片就显示图片 (聊天里是方形), 否则是名字的第一个字. 点对方的头像可以看完整的大图. */
@Composable
private fun Avatar(avatar: AvatarImage, mine: Boolean, fallback: String, size: Int, ringColor: Color? = null) {
    val o = LocalOit.current
    val comm = OitApp.instance.core.comm
    val image = avatar.image
    var full by remember(avatar.source) { mutableStateOf(false) }
    val shape = RoundedCornerShape(if (o.isSerene) OitRadii.sm else 0.dp)
    val rim = ringColor ?: o.hairline()
    if (full && image != null) {
        val fullImage = asyncImage(avatar) {
            val file = comm.avatarFullPath("ai")
            if (file == null || comm.avatarPath("ai") != avatar.source?.file) null else decodeAvatar(file, 2048)
        }
        androidx.compose.ui.window.Dialog(onDismissRequest = { full = false }) {
            Box(Modifier.background(o.bg, RoundedCornerShape(10.dp)).padding(10.dp)) {
                (fullImage ?: image)?.let {
                    androidx.compose.foundation.Image(it, null,
                        Modifier.fillMaxWidth(0.92f).aspectRatio(it.width.toFloat() / it.height))      // 整张原图: 不裁, 等比放大
                }
            }
        }
    }
    if (image != null) {
        val click = if (mine) Modifier else Modifier.clickable { full = true }
        androidx.compose.foundation.Image(image, null,
            Modifier.size(size.dp).clip(shape).border(if (ringColor != null) 2.dp else 1.dp, rim, shape).then(click))
        return
    }
    Box(Modifier.size(size.dp).background(if (mine) o.accent else o.card, shape).border(if (ringColor != null) 2.dp else 1.dp, rim, shape),
        contentAlignment = Alignment.Center) {
        Text(fallback, color = if (mine) o.onAccent else o.text, fontWeight = FontWeight.Bold, fontSize = 14.sp)
    }
}

// ════════════════ 设置 → 沟通: API, 人设, 默认发送的信息, 头像 (即时保存, 没有等待期) ════════════════

@Composable
fun CommSettings(target: String? = null) {
    OitApp.instance.version.collectAsState().value
    val o = LocalOit.current
    val ctx = LocalContext.current
    val core = OitApp.instance.core
    val comm = core.comm
    var readme by remember { mutableStateOf(false) }
    var personaProfile by remember { mutableStateOf<String?>(null) }
    var author by remember { mutableStateOf(false) }
    var avatarWho by remember { mutableStateOf("me") }
    var avatarRevision by remember { mutableIntStateOf(0) }
    var cropUri by remember { mutableStateOf<android.net.Uri?>(null) }
    var showAdvanced by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(target) { if (target == "comm_adv") showAdvanced = true }
    val pickImage = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri -> if (uri != null) cropUri = uri }

    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        val name = runCatching {
            ctx.contentResolver.query(uri, null, null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(c.getColumnIndexOrThrow(OpenableColumns.DISPLAY_NAME)) else null
            }
        }.getOrNull() ?: "persona.txt"
        val saved = runCatching { ctx.contentResolver.openInputStream(uri)?.use { comm.importPersona(name, it) } }.getOrNull() ?: ""
        when {
            saved.isEmpty() -> core.toast(tr("无法导入。请选择 .txt / .md 人设，或已有角色尚未安装的有效 _templates.json。"), "warn")
            com.obliphur.oit.core.PersonaTemplates.isFileName(saved) -> core.toast(tr("人设模板已导入"))
            saved in comm.listPersonas() -> comm.set(persona = saved)
        }
    }

    // 统一收拢：当前选中人设的档案、关系设定与对方头像。
    OitCard(border = if (target == "comm") o.accent else null) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(tr("🎭  人设管理"), fontWeight = FontWeight.Bold, color = o.text, modifier = Modifier.weight(1f))
            PlainButton(tr("写法")) { readme = true }
            Box(Modifier.size(6.dp))
            PlainButton(tr("导入")) { pick.launch(arrayOf("*/*")) }
        }
        val names = comm.personaLabels()
        val selected = comm.personaName()
        if (names.isNotEmpty()) Box(Modifier.padding(top = 8.dp)) {
            Segmented(names, selected) { comm.set(persona = it) }
        }
        val recModel = when (comm.personaTitle(selected).trim().lowercase()) {
            "claudia" -> tr("推荐使用Claude")
            "gemina" -> tr("推荐使用Gemini")
            "charlotte" -> tr("推荐使用ChatGPT")
            else -> ""
        }
        if (recModel.isNotEmpty()) {
            Text(recModel, color = o.accent, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
        }
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (selected.isNotEmpty()) PlainButton(tr("人设简介")) { personaProfile = comm.readPersonaProfile(selected) }
            val pProf = if (selected.isNotEmpty()) comm.readPartnerProfile(selected) else ""
            if (pProf.isNotEmpty()) PlainButton(tr("伴侣档案")) { personaProfile = pProf }
            PlainButton(tr("创建人设")) { author = true }
        }
        if (comm.claudiaDiffers()) Row(Modifier.padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(tr("Claudia 的内容和默认人设不一样"), color = o.dim, fontSize = 12.sp, modifier = Modifier.weight(1f))
            PlainButton(tr("还原")) { comm.restoreClaudia(); core.toast(tr("已还原默认人设")) }
        }

        HorizontalDivider(color = o.border.copy(alpha = 0.6f), modifier = Modifier.padding(vertical = 8.dp))
        val candidates = names.filter { !comm.personaTitle(it.first).trim().equals("assistant", true) }
        val primary = comm.primaryPersona()
        var primaryOpen by remember { mutableStateOf(false) }
        val primaryLabel = candidates.firstOrNull { it.first == primary }?.second ?: tr("无（纯友谊）")
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(tr("主人设"), color = o.text, fontSize = 14.sp, modifier = Modifier.weight(1f))
            Box {
                TextButton({ primaryOpen = true }) { Text("▾  $primaryLabel", color = o.text) }
                DropdownMenu(primaryOpen, { primaryOpen = false }) {
                    DropdownMenuItem(
                        text = { Text(tr("无（纯友谊）"), color = if (primary.isEmpty()) o.accent else o.text) },
                        onClick = { primaryOpen = false; comm.setPrimaryPersona("") }
                    )
                    for ((fname, lab) in candidates) {
                        DropdownMenuItem(
                            text = { Text(lab, color = if (fname == primary) o.accent else o.text) },
                            onClick = { primaryOpen = false; comm.setPrimaryPersona(fname) }
                        )
                    }
                }
            }
        }
        val modeChoices = listOf(
            "unset" to tr("未设定（默认）"),
            "single" to tr("单身"),
            "partnered" to tr("已有伴侣"),
            "natural" to tr("自然发展")
        )
        val freqChoices = listOf(
            "ask_only" to tr("仅被询问时"),
            "occasional" to tr("偶尔提及"),
            "natural" to tr("自然分享")
        )
        val isAssistant = comm.personaTitle(selected).trim().equals("assistant", true)
        if (selected.isNotEmpty() && !isAssistant && selected != primary) {
            val cfg = comm.partnerConfig(selected)
            var modeOpen by remember(selected) { mutableStateOf(false) }
            var freqOpen by remember(selected) { mutableStateOf(false) }
            val modeLabel = modeChoices.firstOrNull { it.first == cfg.mode }?.second ?: tr("未设定（默认）")
            val freqLabel = freqChoices.firstOrNull { it.first == cfg.freq }?.second ?: tr("偶尔提及")
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(tr("伴侣状态"), color = o.dim, fontSize = 13.sp, modifier = Modifier.weight(1f))
                Box {
                    TextButton({ modeOpen = true }) { Text("▾  $modeLabel", color = o.text) }
                    DropdownMenu(modeOpen, { modeOpen = false }) {
                        for ((mKey, mText) in modeChoices) {
                            DropdownMenuItem(
                                text = { Text(mText, color = if (mKey == cfg.mode) o.accent else o.text) },
                                onClick = { modeOpen = false; comm.setPartnerConfig(selected, mode = mKey) }
                            )
                        }
                    }
                }
            }
            if (cfg.mode == "partnered" || cfg.mode == "natural") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(tr("伴侣话题频率"), color = o.dim, fontSize = 13.sp, modifier = Modifier.weight(1f))
                    Box {
                        TextButton({ freqOpen = true }) { Text("▾  $freqLabel", color = o.text) }
                        DropdownMenu(freqOpen, { freqOpen = false }) {
                            for ((fKey, fText) in freqChoices) {
                                DropdownMenuItem(
                                    text = { Text(fText, color = if (fKey == cfg.freq) o.accent else o.text) },
                                    onClick = { freqOpen = false; comm.setPartnerConfig(selected, freq = fKey) }
                                )
                            }
                        }
                    }
                }
            }
        }
        if (comm.showAvatar && selected.isNotEmpty()) {
            HorizontalDivider(color = o.border.copy(alpha = 0.6f), modifier = Modifier.padding(vertical = 8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(tr("对方头像"), color = o.dim, fontSize = 13.sp, modifier = Modifier.width(72.dp))
                val aiAvatar = rememberAvatar(comm, "ai", comm.version, avatarRevision)
                Avatar(aiAvatar, false, "—", 40)
                Box(Modifier.weight(1f))
                PlainButton(tr("选择")) { avatarWho = "ai"; pickImage.launch("image/*") }
                if (aiAvatar.source != null) {
                    Box(Modifier.size(6.dp))
                    PlainButton(tr("移除")) { comm.removeAvatar("ai"); avatarRevision++ }
                }
            }
        }
    }

    personaProfile?.let { PersonaProfileDialog(it) { personaProfile = null } }
    if (author) PersonaAuthorDialog(comm, { author = false }) {
        comm.set(persona = it)
        author = false
    }

    OitCard {
        Text(tr("🧑  我的身份背景"), fontWeight = FontWeight.Bold, color = o.text)
        var profile by remember { mutableStateOf(comm.userProfile) }
        OutlinedTextField(profile, { profile = it.take(Comm.MAX_PROFILE); comm.set(userProfile = profile) },
            modifier = Modifier.fillMaxWidth().padding(top = 6.dp), minLines = 3, maxLines = 8)
        Text(tr("只在这段对话的第一轮发送, 改动在下一段对话生效."), color = o.dim, fontSize = 12.sp,
            modifier = Modifier.padding(top = 4.dp))
        var adult by remember(comm.userAdult) { mutableStateOf(comm.userAdult) }
        SwitchRow(tr("我已满 18 岁（成年状态，同步至已绑定设备）"), adult) {
            comm.setUserAdult(it)
            adult = comm.userAdult
        }
        SwitchRow(tr("显示头像"), comm.showAvatar) { comm.set(showAvatar = it) }
        if (comm.showAvatar) Row(Modifier.padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(tr("我的头像"), color = o.dim, fontSize = 13.sp, modifier = Modifier.width(72.dp))
            val meAvatar = rememberAvatar(comm, "me", comm.version, avatarRevision)
            Avatar(meAvatar, true, "—", 40)
            Box(Modifier.weight(1f))
            PlainButton(tr("选择")) {
                if (comm.personaName().isEmpty()) core.toast(tr("还没有选人设"), "warn")
                else { avatarWho = "me"; pickImage.launch("image/*") }
            }
            if (meAvatar.source != null) {
                Box(Modifier.size(6.dp))
                PlainButton(tr("移除")) { comm.removeAvatar("me"); avatarRevision++ }
            }
        }
    }

    // 低频行为与模型选项默认折叠。
    OitCard(border = if (target == "comm_adv") o.accent else null) {
        Row(
            Modifier.fillMaxWidth().clickable { showAdvanced = !showAdvanced },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(tr(if (showAdvanced) "▾  高级参数" else "▸  高级参数"), fontWeight = FontWeight.Bold, color = o.text, modifier = Modifier.weight(1f))
        }
        if (showAdvanced) {
            HorizontalDivider(color = o.border.copy(alpha = 0.6f), modifier = Modifier.padding(vertical = 8.dp))
            SwitchRow(tr("使用解答图片模式"), comm.answerImages) { comm.set(answerImages = it) }
            SwitchRow(tr("允许非正在聊天的人发起对话"), comm.bgPro) { comm.set(bgPro = it) }
            Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(tr("主动谈话语言"), color = o.text, modifier = Modifier.weight(1f))
                var langOpen by remember { mutableStateOf(false) }
                Box {
                    TextButton({ langOpen = true }) { Text("▾  " + comm.proLang.ifEmpty { tr("不指定") }, color = o.text) }
                    DropdownMenu(langOpen, { langOpen = false }) {
                        for (lang in listOf("") + Comm.PRO_LANGS) DropdownMenuItem(
                            text = { Text(lang.ifEmpty { tr("不指定") }, color = if (lang == comm.proLang) o.accent else o.text) },
                            onClick = { langOpen = false; comm.set(proLang = lang) })
                    }
                }
            }
            SwitchRow(tr("日程跟随"), comm.schedFollow) { comm.set(schedFollow = it) }
            SwitchRow(tr("情景房间：对移动作出反应"), comm.reactToMove) { comm.set(reactToMove = it) }
        }
    }
    cropUri?.let { u ->
        AvatarCropDialog(u) { bmp, full ->
            cropUri = null
            if (bmp != null) {
                val who = avatarWho
                Thread {
                    val ok = comm.saveAvatar(who, bmp, full)
                    OitApp.instance.main {
                        if (!ok) core.toast(tr("保存头像失败."), "warn")
                        avatarRevision++
                    }
                }.apply { isDaemon = true }.start()
            }
        }
    }

    if (readme) AlertDialog(onDismissRequest = { readme = false }, containerColor = o.bg,
        title = { Text(tr("🎭  人设")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(CommText.readme(), color = o.text, fontSize = 13.sp)
                Text(comm.personas.path, color = o.dim, fontSize = 11.sp, modifier = Modifier.padding(top = 8.dp))
            }
        },
        confirmButton = { TextButton({ readme = false }) { Text(tr("关闭"), color = o.accent) } })
}

@Composable
private fun SwitchRow(label: String, value: Boolean, onChange: (Boolean) -> Unit) {
    val o = LocalOit.current
    Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = o.text, modifier = Modifier.weight(1f))
        Switch(value, onChange, colors = SwitchDefaults.colors(checkedTrackColor = o.accent, checkedThumbColor = o.onAccent))
    }
}

@Composable
private fun MusicReviewDialog(comm: Comm, onDismiss: () -> Unit) {
    val o = LocalOit.current
    val ctx = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val input = remember { comm.musicInput() }
    var branch by remember { mutableStateOf("review") }
    var reference by remember { mutableStateOf<java.io.File?>(null) }
    var performance by remember { mutableStateOf<java.io.File?>(null) }
    var recorded by remember { mutableStateOf<ByteArray?>(null) }
    var ports by remember { mutableStateOf(input.ports()) }
    var recording by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    val pickReference = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) Thread {
            val ext = ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0)?.substringAfterLast('.', "") else ""
            }.orEmpty().ifBlank { ctx.contentResolver.getType(uri)?.substringAfter('/') ?: "mid" }
            val target = java.io.File(ctx.cacheDir, "music-review-reference.$ext")
            try {
                ctx.contentResolver.openInputStream(uri)?.use { ins -> target.outputStream().use { out -> ins.copyTo(out) } }
                OitApp.instance.main { reference = target; status = "" }
            } catch (e: Exception) {
                val msg = e.message.orEmpty()
                OitApp.instance.main { status = msg }
            }
        }.apply { isDaemon = true; start() }
    }
    val pickPerformance = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) Thread {
            val ext = ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0)?.substringAfterLast('.', "mid") else "mid"
            } ?: "mid"
            val target = java.io.File(ctx.cacheDir, "music-review-performance.$ext")
            try {
                ctx.contentResolver.openInputStream(uri)?.use { ins -> target.outputStream().use { out -> ins.copyTo(out) } }
                OitApp.instance.main { performance = target; recorded = null; status = "" }
            } catch (e: Exception) {
                val msg = e.message.orEmpty()
                OitApp.instance.main { status = msg }
            }
        }.apply { isDaemon = true; start() }
    }
    val requestBluetooth = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        status = if (input.scanBluetooth()) tr("正在搜索蓝牙 MIDI 设备") else tr("无法搜索蓝牙 MIDI 设备")
    }
    LaunchedEffect(lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                ports = input.ports()
                if (input.error.isNotEmpty()) status = input.error
                kotlinx.coroutines.delay(500)
            }
        }
    }
    DisposableEffect(Unit) { onDispose { input.close() } }
    AlertDialog(onDismissRequest = { if (!busy) onDismiss() }, containerColor = o.bg,
        title = { Text(tr("乐曲分析"), color = o.text) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                androidx.compose.foundation.layout.Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton({ if (!recording) { branch = "review"; status = "" } }, enabled = !busy && !recording) {
                        Text(tr("1. 演奏复盘"), color = if (branch == "review") o.accent else o.dim)
                    }
                    OutlinedButton({ if (!recording) { branch = "score"; status = "" } }, enabled = !busy && !recording) {
                        Text(tr("2. 原曲解析"), color = if (branch == "score") o.accent else o.dim)
                    }
                }
                Text(
                    if (branch == "review") tr("对比参考乐谱与你的演奏文件或实时 MIDI，输出客观练习评判。")
                    else tr("只上传一份原乐谱或 MIDI，无需对比，提取调性、速度、力度、踏板与分小节特征，由对方解析演奏技巧与具体情感。"),
                    color = o.dim, fontSize = 12.sp
                )
                OutlinedButton({ pickReference.launch(arrayOf("audio/midi", "audio/x-midi", "audio/*", "application/xml", "application/vnd.recordare.musicxml+xml", "application/vnd.recordare.musicxml", "*/*")) }, enabled = !busy) {
                    Text(reference?.name ?: comm.selectedScore()?.optString("title")?.takeIf { it.isNotEmpty() }?.let { tr("当前选曲: {title}", "title" to it) } ?: if (branch == "review") tr("选择参考 MIDI 或 MusicXML") else tr("选择原乐谱或 MIDI"))
                }
                if (branch == "review") {
                    OutlinedButton({ pickPerformance.launch(arrayOf("audio/*")) }, enabled = !busy) {
                        Text(performance?.name ?: tr("选择演奏 MIDI 或录音"))
                    }
                    if (!recording) {
                        androidx.compose.foundation.layout.Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton({
                                val permissions = if (android.os.Build.VERSION.SDK_INT >= 31)
                                    listOf(android.Manifest.permission.BLUETOOTH_SCAN, android.Manifest.permission.BLUETOOTH_CONNECT)
                                else listOf(android.Manifest.permission.ACCESS_FINE_LOCATION)
                                if (android.os.Build.VERSION.SDK_INT >= 23) {
                                    val missing = permissions
                                        .filter { androidx.core.content.ContextCompat.checkSelfPermission(ctx, it) != android.content.pm.PackageManager.PERMISSION_GRANTED }
                                    if (missing.isEmpty()) { input.scanBluetooth(); status = tr("正在搜索蓝牙 MIDI 设备") }
                                    else requestBluetooth.launch(missing.toTypedArray())
                                } else { input.scanBluetooth(); status = tr("正在搜索蓝牙 MIDI 设备") }
                            }, enabled = !busy) { Text(tr("扫描蓝牙 MIDI")) }
                        }
                        ports.forEach { port ->
                            TextButton({
                                input.start(port); recording = input.recording; status = if (input.recording) tr("等待 MIDI 首音") else input.error
                            }, enabled = !busy) { Text(tr("录制: {name}", "name" to port.name), color = o.accent) }
                        }
                    } else {
                        Text(tr("MIDI 首音数: {count}", "count" to input.noteCount), color = o.text)
                        OutlinedButton({
                            try {
                                recorded = input.stop()
                                performance = java.io.File(ctx.cacheDir, "music-review-recording.mid").also { it.writeBytes(recorded!!) }
                                recording = false; status = tr("MIDI 录制完成")
                            } catch (e: Exception) { recording = false; status = e.message.orEmpty() }
                        }) { Text(tr("停止录制")) }
                    }
                }
                if (status.isNotEmpty()) Text(status, color = o.dim, fontSize = 12.sp)
            }
        },
        confirmButton = {
            TextButton(onClick = {
                if (busy) return@TextButton
                val score = reference ?: comm.selectedScore()?.optString("path")?.takeIf { it.isNotEmpty() }?.let { java.io.File(it) }
                if (branch == "score") {
                    if (score == null) { status = tr("请先选择原乐谱或 MIDI 文件."); return@TextButton }
                    busy = true; status = tr("正在解析原曲乐谱…")
                    Thread {
                        var reply = ""; var failure = ""
                        try { reply = comm.analyzeScore(score) }
                        catch (e: Exception) { failure = e.message.orEmpty() }
                        android.os.Handler(android.os.Looper.getMainLooper()).post {
                            busy = false
                            if (failure.isNotEmpty()) status = failure
                            else {
                                comm.setMusicReviewDraft(reply, 0L, "🎼 原曲解析")
                                onDismiss()
                            }
                        }
                    }.apply { isDaemon = true; start() }
                    return@TextButton
                }
                val played = performance
                if (score == null || played == null) { status = tr("请选择参考曲目和演奏文件，或录制 MIDI"); return@TextButton }
                busy = true; status = tr("正在分析演奏")
                Thread {
                    var reply = ""; var wait = 0L; var failure = ""
                    try { val result = comm.evaluateMusic(score, played, recorded); reply = result.first; wait = result.second }
                    catch (e: Exception) { failure = e.message.orEmpty() }
                    android.os.Handler(android.os.Looper.getMainLooper()).post {
                        busy = false
                        if (failure.isNotEmpty()) status = failure
                        else {
                            comm.setMusicReviewDraft(reply, wait, "🎼 演奏复盘")
                            onDismiss()
                        }
                    }
                }.apply { isDaemon = true; start() }
            }, enabled = !busy && !recording) { Text(if (busy) tr("正在分析…") else tr("开始分析"), color = o.accent) }
        },
        dismissButton = { TextButton(onClick = onDismiss, enabled = !busy) { Text(tr("取消"), color = o.dim) } })
}
