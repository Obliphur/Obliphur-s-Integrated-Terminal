package com.obliphur.oit.ui

import android.content.pm.ActivityInfo
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.obliphur.oit.OitApp
import com.obliphur.oit.sync.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.isActive
import kotlinx.coroutines.selects.onTimeout
import kotlinx.coroutines.selects.select
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable
internal fun ToolboxScreen(act: MainActivity, tab: String, drawerClosed: Boolean, setTab: (String) -> Unit, pair: () -> Unit) {
    val o = LocalOit.current
    if (tab == "toolbox") {
        BackHandler(drawerClosed) { setTab("basic") }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(OitSpacing.md),
            verticalArrangement = Arrangement.spacedBy(OitSpacing.sm)) {
            PlainButton("‹ 基本设置") { setTab("basic") }
            OitCard(Modifier.clickable { setTab("orchestra") }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Orchestra 手机端", color = o.text, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                    Text("打开 ›", color = o.accent)
                }
            }
        }
        return
    }
    var selected by rememberSaveable { mutableStateOf<String?>(null) }
    val sync = OitApp.instance.sync
    val session = remember(sync, selected) { MobileSession(sync, selected) }
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(session, owner) {
        owner.repeatOnLifecycle(Lifecycle.State.RESUMED) { session.poll() }
    }
    val data = session.data
    val office = data != null && session.section == "office"
    BackHandler(drawerClosed) {
        if (office) session.section = "messages" else setTab("toolbox")
    }
    var landscape by remember(office, session, data?.canvas) { mutableStateOf(false) }
    // 离开排练楼、断线、切换设备或画布都会释放方向请求。
    if (office && landscape) DisposableEffect(act) {
        val previous = act.requestedOrientation
        val requested = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        act.requestedOrientation = requested
        onDispose {
            if (act.requestedOrientation == requested) act.requestedOrientation = previous
        }
    }
    key(session, data?.canvas, session.section) {
        LazyColumn(Modifier.fillMaxSize().imePadding(), contentPadding = PaddingValues(OitSpacing.md),
            verticalArrangement = Arrangement.spacedBy(OitSpacing.sm)) {
            item {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PlainButton("‹ 工具箱") { setTab("toolbox") }
                    Box(Modifier.weight(1f)) {
                        val pc = session.computers.firstOrNull { it.id == session.pc }
                        if (session.computers.isNotEmpty()) {
                            var menu by remember { mutableStateOf(false) }
                            Text((pc?.name ?: "选择 PC") + " ▾", color = o.accent, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.fillMaxWidth().clickable(enabled = !session.writing) { menu = true }.padding(vertical = 12.dp))
                            DropdownMenu(menu, { menu = false }) {
                                session.computers.forEach { device ->
                                    DropdownMenuItem(text = { Text("${device.name} · ${device.id.takeLast(6)}") },
                                        onClick = { menu = false; selected = device.id })
                                }
                            }
                        }
                    }
                    if (office) PlainButton(if (landscape) "恢复方向" else "横屏") { landscape = !landscape }
                    else if (data != null) PlainButton("刷新", !session.busy) { session.refresh() }
                }
            }
            if (session.notice.isNotEmpty()) item {
                Dim(session.notice, color = if (session.warning) o.warn else o.success)
            }
            if (data == null) {
                item {
                    OitCard {
                        if (session.error == null) StatusRow("正在连接 PC…", o.accent)
                        else {
                            StatusRow("离线 · 需要连接 PC", o.danger)
                            Heading(session.error.orEmpty())
                            Dim("请将手机与 PC 接入同一局域网，打开 PC 端 OIT 和 Orchestra 后重连。")
                            Row(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                AccentButton(if (session.busy) "连接中…" else "重新连接", !session.busy) { session.refresh() }
                                if (sync != null) PlainButton("设备同步", onClick = pair)
                            }
                        }
                    }
                }
                return@LazyColumn
            }
            item {
                StatusRow(data.name + if (data.paused) " · 已暂停" else " · 已连接", if (data.paused) o.warn else o.success)
                Spacer(Modifier.height(8.dp))
                val count = data.tasks.count { it.pending }
                val tasks = if (count > 0) "任务 · $count" else "任务"
                Segmented(listOf("messages" to "消息", "tasks" to tasks, "config" to "配置", "office" to "排练楼"), session.section) {
                    session.section = it
                }
            }
            when (session.section) {
                "messages" -> {
                    val room = data.rooms.firstOrNull { it.id == session.target } ?: data.rooms.firstOrNull()
                    if (room == null) item { Dim("暂无员工或主管") }
                    else {
                        item { Composer(session, data, room) }
                        val messages = data.messages.filter { it.room == room.id }
                        if (messages.isEmpty()) item { Dim("暂无消息") }
                        else items(messages.asReversed()) { message ->
                            OitCard {
                                val time = remember(message.time) {
                                    runCatching { messageTime.format(Instant.ofEpochSecond(message.time).atZone(ZoneId.systemDefault())) }.getOrDefault("")
                                }
                                Dim("${message.from} · $time")
                                Text(message.text, color = o.text)
                            }
                        }
                    }
                }
                "tasks" -> {
                    if (data.tasks.isEmpty()) item { Dim("暂无任务") }
                    items(data.tasks, key = { it.id }) { task ->
                        val expanded = session.expanded == task.id
                        val form = task.form
                        OitCard {
                            Column(Modifier.fillMaxWidth().clickable { session.expanded = if (expanded) null else task.id }) {
                                Text(task.title, color = o.text, fontWeight = FontWeight.Bold)
                                val state = when {
                                    form != null -> "待填写"
                                    task.pending -> "${task.status} · 请在电脑处理"
                                    else -> task.status
                                }
                                Dim(listOf(state, task.owner, task.progress).filter { it.isNotBlank() }.joinToString(" · "),
                                    color = if (task.pending) o.warn else o.accent)
                                if (expanded && task.detail != form?.title) Text(task.detail.ifBlank { "暂无详情" }, color = o.text)
                                Dim(if (expanded) "收起 ▴" else if (form != null) "填写信息表 ▾" else "查看详情 ▾")
                            }
                            if (expanded && form != null) key(task.rev, form.id) {
                                val draft = session.formDrafts.getOrPut(task.formKey) { mutableStateMapOf() }
                                OrchestraFormEditor(form, draft, session.busy, onLater = { session.expanded = null }) { declined ->
                                    val values = draft.toMap()
                                    session.submit(data, if (declined) "已拒绝" else "信息表已提交") { client ->
                                        client.respond(data, task, values, declined)
                                        session.formDrafts.remove(task.formKey)
                                        session.expanded = null
                                    }
                                }
                            }
                        }
                    }
                }
                "config" -> item { ConfigEditor(session, data) }
                "office" -> {
                    if (data.floors.isEmpty()) item { Dim("暂无楼层") }
                    val staff = data.rooms.associateBy { it.id }
                    data.floors.forEach { floor ->
                        item {
                            Heading(floor.label)
                            if (floor.rooms.isEmpty()) Dim("暂无房间")
                        }
                        item { FloorPlan(floor, staff) { id -> session.target = id; session.section = "messages" } }
                    }
                }
            }
        }
    }
}

private val messageTime = DateTimeFormatter.ofPattern("MM-dd HH:mm")

@Composable
private fun ContextMeter(usage: OrchestraContext) {
    val o = LocalOit.current
    val color = if (usage.atLimit) o.warn else o.accent
    val percent = usage.used * 100.0 / usage.window
    val label = if (percent < 0.1) "<0.1%" else "%.1f%%".format(percent)
    val line = if (usage.limit > 0) " · 压缩线 %.0f%%".format(usage.limit * 100.0 / usage.window) else ""
    Dim("上下文 " + (if (usage.estimated) "≈" else "") + label + " · %,d / %,d".format(usage.used, usage.window) + line, size = 12, color = color)
    Canvas(Modifier.fillMaxWidth().padding(top = 4.dp, bottom = 10.dp).height(5.dp)) {
        val radius = CornerRadius(size.height / 2)
        drawRoundRect(o.border, cornerRadius = radius)
        val width = (size.width * usage.fraction).coerceAtLeast(2.dp.toPx()).coerceAtMost(size.width)
        drawRoundRect(color, size = Size(width, size.height), cornerRadius = radius)
        if (usage.limit > 0) {
            val x = size.width * usage.limit / usage.window
            drawLine(o.text, Offset(x, 0f), Offset(x, size.height), 2.dp.toPx())
        }
    }
}

@Composable
private fun Composer(session: MobileSession, data: OrchestraSnapshot, room: OrchestraRoom) {
    val o = LocalOit.current
    val draft = session.drafts[room.id].orEmpty()
    val length = draft.codePointCount(0, draft.length)
    OitCard {
        Box {
            var menu by remember { mutableStateOf(false) }
            Text("${room.name} · ${room.status} ▾", color = o.text, fontWeight = FontWeight.Bold,
                modifier = Modifier.fillMaxWidth().clickable { menu = true }.padding(vertical = 10.dp))
            DropdownMenu(menu, { menu = false }) {
                data.rooms.forEach { other ->
                    DropdownMenuItem(text = { Text("${other.name} · ${other.status}") }, onClick = {
                        session.target = other.id; menu = false
                    })
                }
            }
        }
        room.context?.let { ContextMeter(it) }
        if (!room.sendable) Dim("当前不可发送")
        else {
            key(room.id) {
                OutlinedTextField(draft, { session.drafts[room.id] = it }, Modifier.fillMaxWidth(), enabled = !session.writing,
                    label = { Text(if (room.id == "main") "给主管留言" else "发给 ${room.name}") }, maxLines = 5, isError = length > OrchestraProtocol.MAX_MESSAGE)
            }
            Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Dim("$length / ${OrchestraProtocol.MAX_MESSAGE}", Modifier.weight(1f))
                AccentButton(if (session.writing) "提交中…" else "发送", !session.busy && draft.isNotBlank() && length <= OrchestraProtocol.MAX_MESSAGE) {
                    session.submit(data, "已发送给 ${room.name}") { client ->
                        client.send(data, room.id, draft)
                        if (session.drafts[room.id] == draft) session.drafts.remove(room.id)
                    }
                }
            }
        }
    }
}

private data class ConfigDraft(val base: OrchestraConfig, val timeout: String = base.timeout.toString(), val retries: String = base.retries.toString())

@Composable
private fun ConfigEditor(session: MobileSession, data: OrchestraSnapshot) {
    val draft = session.config ?: ConfigDraft(data.config)
    val timeout = draft.timeout.toIntOrNull() ?: -1
    val retries = draft.retries.toIntOrNull() ?: -1
    val stale = draft.base != data.config
    OitCard {
        Heading("系统默认策略")
        OutlinedTextField(draft.timeout, { session.config = draft.copy(timeout = it) }, Modifier.fillMaxWidth(),
            label = { Text("超时秒数（10–1800）") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            singleLine = true, enabled = !session.writing, isError = timeout !in 10..1800)
        OutlinedTextField(draft.retries, { session.config = draft.copy(retries = it) }, Modifier.fillMaxWidth(),
            label = { Text("重试次数（0–10）") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            singleLine = true, enabled = !session.writing, isError = retries !in 0..10)
        if (stale) Dim("PC 配置已更改，请重新载入。", color = LocalOit.current.warn)
        Row(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            AccentButton("保存到 PC", !session.busy && !stale && timeout in 10..1800 && retries in 0..10 &&
                (timeout != data.config.timeout || retries != data.config.retries)) {
                session.submit(data, "配置已保存") { client ->
                    client.configure(data, OrchestraConfig(timeout, retries))
                    session.config = null
                }
            }
            if (session.config != null) PlainButton("重新载入", !session.writing) { session.config = null }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FloorPlan(floor: OfficeFloor, staff: Map<String, OrchestraRoom>, open: (String) -> Unit) {
    val o = LocalOit.current
    val columns = (LocalConfiguration.current.screenWidthDp / 176).coerceIn(1, 5)
    FlowRow(Modifier.fillMaxWidth(), maxItemsInEachRow = columns,
        horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        floor.rooms.forEach { room ->
            OitCard(Modifier.weight(1f), border = if (room.members.isEmpty()) o.border else o.accent) {
                Text(room.name, color = o.text, fontWeight = FontWeight.Bold)
                if (room.members.isEmpty()) Dim("空房间")
                room.members.forEach { id ->
                    val member = staff[id]
                    if (member == null) Dim(id) else Row(Modifier.fillMaxWidth().clickable { open(id) }.padding(vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Dot(if (member.sendable) o.accent else o.dim)
                        Column { Text(member.name, color = o.text); Dim(member.status) }
                    }
                }
            }
        }
    }
}

private val OrchestraTask.formKey get() = Triple(id, rev, form?.id)

/** 仅前台持有单个请求循环。写入只交给当前循环，不跨生命周期排队或重发。 */
private class MobileSession(private val sync: SyncService?, selected: String?) {
    var pc by mutableStateOf(selected)
    var computers by mutableStateOf(emptyList<OrchestraPc>())
    var data by mutableStateOf<OrchestraSnapshot?>(null)
    var error by mutableStateOf<String?>(null)
    var notice by mutableStateOf("")
    var warning by mutableStateOf(false)
    var busy by mutableStateOf(true)
    var writing by mutableStateOf(false)
    var section by mutableStateOf("messages")
    var target by mutableStateOf("main")
    var expanded by mutableStateOf<String?>(null)
    var config by mutableStateOf<ConfigDraft?>(null)
    val drafts = mutableStateMapOf<String, String>()
    // 草稿只存在本次页面内存中，临时打开系统浏览器不丢失，任务失效后立即移除。
    val formDrafts = mutableMapOf<Triple<String, Long?, String?>, MutableMap<String, Any>>()
    private var canvas: String? = null
    private class Action(val success: String, val write: (suspend (OrchestraClient) -> Unit)?)
    private var actions: Channel<Action>? = null

    fun refresh() = enqueue(Action("", null))
    fun submit(source: OrchestraSnapshot, success: String, write: suspend (OrchestraClient) -> Unit) {
        if (data === source && error == null) enqueue(Action(success, write))
    }
    private fun enqueue(action: Action) {
        val queue = actions ?: return
        if (busy) return
        // 主线程可能在 trySend 内立即恢复接收者，先锁定按钮，不缓存待发写入。
        busy = true
        writing = action.write != null
        if (queue.trySend(action).isFailure) {
            busy = false
            writing = false
        }
    }

    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    suspend fun poll() {
        val queue = Channel<Action>(Channel.RENDEZVOUS)
        actions = queue
        try {
            var action: Action? = null
            while (kotlin.coroutines.coroutineContext.isActive) {
                busy = true
                if (action != null) notice = ""
                try {
                    computers = OrchestraClient.computers(sync)
                    if (pc == null) pc = computers.firstOrNull()?.id
                    val id = pc
                    if (sync == null || sync.dead) throw OrchestraOffline("设备同步不可用，请重新打开 OIT。")
                    if (computers.isEmpty()) throw OrchestraOffline("请在「设备同步」中绑定 PC。")
                    if (id == null || computers.none { it.id == id }) throw OrchestraOffline("请重新选择已绑定的 PC。")
                    val client = OrchestraClient(sync, id)
                    val command = action
                    if (command?.write != null) {
                        try {
                            command.write.invoke(client)
                            notice = command.success
                            warning = false
                        } catch (e: OrchestraRejected) {
                            warning = true
                            notice = e.reason
                        }
                        writing = false
                    }
                    val next = client.snapshot()
                    if (canvas != next.canvas) {
                        drafts.clear(); formDrafts.clear(); config = null; target = "main"; expanded = null
                        canvas = next.canvas
                    }
                    formDrafts.keys.retainAll(next.tasks.mapTo(mutableSetOf()) { it.formKey })
                    data = next
                    error = null
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    data = null
                    error = when (e) {
                        is OrchestraOffline -> e.reason
                        is OrchestraRejected -> e.reason
                        else -> "无法连接到 PC 端 Orchestra。"
                    }
                } finally {
                    if (writing) {
                        warning = true
                        notice = "提交结果未确认，请先在 PC 核对。"
                        writing = false
                    }
                }
                busy = false
                // 轮询和用户操作二选一，避免超时与接收同时发生时吞掉写入。
                action = select<Action?> {
                    queue.onReceive { it }
                    onTimeout(5000L) { null }
                }
            }
        } finally {
            actions = null
            queue.cancel()
            data = null
            busy = true
            writing = false
        }
    }
}
