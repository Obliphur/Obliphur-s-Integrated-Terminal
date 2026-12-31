package com.obliphur.oit.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.Fmt
import com.obliphur.oit.core.TState
import com.obliphur.oit.core.computeF
import com.obliphur.oit.core.f1
import com.obliphur.oit.core.f2
import com.obliphur.oit.core.fmtHm
import com.obliphur.oit.core.fmtMs
import com.obliphur.oit.core.numText
import com.obliphur.oit.core.secondsBetween
import com.obliphur.oit.core.tr
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId

// ════════════════ Timer 页 (MECHANICS 6) ════════════════

/** 居中的胶囊状态徽章 (圆点 + 状态文字). */
@Composable
private fun StatusBadge(text: String, color: Color) {
    val o = LocalOit.current
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .background(color.copy(alpha = 0.12f), RoundedCornerShape(999.dp))
            .border(1.dp, color.copy(alpha = 0.28f), RoundedCornerShape(999.dp))
            .padding(horizontal = 12.dp, vertical = 5.dp),
    ) {
        Box(Modifier.size(7.dp).background(color, CircleShape))
        Spacer(Modifier.width(7.dp))
        Text(text, color = if (color == o.dim) o.text.copy(alpha = 0.85f) else color,
            fontSize = 12.sp, fontWeight = FontWeight.Medium, letterSpacing = 0.3.sp)
    }
}

/** 轻量次级动作按钮 (睡眠 / 外出 等辅助操作, 视觉权重低于主操作). */
@Composable
private fun SubtleActionButton(text: String, enabled: Boolean = true, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val o = LocalOit.current
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.height(40.dp),
        shape = RoundedCornerShape(10.dp),
        border = BorderStroke(1.dp, if (enabled) o.border else o.border.copy(alpha = 0.5f)),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = o.card.copy(alpha = 0.6f),
            contentColor = o.dim,
            disabledContainerColor = o.bg,
            disabledContentColor = o.dim.copy(alpha = 0.5f),
        ),
        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 0.dp),
    ) {
        Text(text, fontSize = 13.sp, fontWeight = FontWeight.Medium,
            color = if (enabled) o.text.copy(alpha = 0.8f) else o.dim.copy(alpha = 0.5f))
    }
}

/** 宽幅主操作按钮 (支持都市之意 prescriptMark). */
@Composable
private fun PrimaryHeroButton(
    text: String,
    enabled: Boolean = true,
    modifier: Modifier = Modifier,
    mark: Boolean = false,
    onClick: () -> Unit,
) {
    val o = LocalOit.current
    val button: @Composable (Modifier) -> Unit = { m ->
        Button(
            onClick = onClick,
            enabled = enabled,
            modifier = m.height(48.dp),
            shape = RoundedCornerShape(12.dp),
            colors = ButtonDefaults.buttonColors(
                containerColor = o.accent,
                contentColor = o.onAccent,
                disabledContainerColor = o.border.copy(alpha = 0.6f),
                disabledContentColor = o.dim,
            ),
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = 0.dp),
        ) {
            Text(text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.3.sp)
        }
    }
    if (!mark) button(modifier)
    else Box(modifier, contentAlignment = Alignment.Center) {
        button(Modifier.fillMaxWidth())
        PrescriptMark(Modifier.align(Alignment.CenterStart).padding(start = 8.dp))
    }
}

/** 宽幅次要主排按钮 (如暂停专注 / 开始休息, 保留 prescriptMark 支持). */
@Composable
private fun SecondaryHeroButton(
    text: String,
    enabled: Boolean = true,
    modifier: Modifier = Modifier,
    mark: Boolean = false,
    onClick: () -> Unit,
) {
    val o = LocalOit.current
    val button: @Composable (Modifier) -> Unit = { m ->
        OutlinedButton(
            onClick = onClick,
            enabled = enabled,
            modifier = m.height(44.dp),
            shape = RoundedCornerShape(12.dp),
            border = BorderStroke(1.dp, if (enabled) o.border else o.border.copy(alpha = 0.55f)),
            colors = ButtonDefaults.outlinedButtonColors(
                containerColor = o.card,
                contentColor = o.text,
                disabledContainerColor = o.bg,
                disabledContentColor = o.dim.copy(alpha = 0.6f),
            ),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 0.dp),
        ) {
            Text(text, fontSize = 14.sp, fontWeight = FontWeight.Medium,
                color = if (enabled) o.text else o.dim.copy(alpha = 0.6f))
        }
    }
    if (!mark) button(modifier)
    else Box(modifier, contentAlignment = Alignment.Center) {
        button(Modifier.fillMaxWidth())
        PrescriptMark(Modifier.align(Alignment.CenterStart).padding(start = 6.dp))
    }
}

/** "我累了": 手机上固定在 Timer 页的右下角, 半透明 (合约中 / 外出中 / 本周已领完时隐藏). 由主界面叠在页面上. */
@Composable
fun BonusCorner(modifier: Modifier = Modifier) {
    LocalTick.current.value
    val o = LocalOit.current
    val core = OitApp.instance.core
    val t = core.timer
    if (core.contract.active || core.outing != null || t.bonusLeftThisWeek() <= 0) return
    TextButton({ t.onBonusClick() }, modifier.alpha(0.5f).padding(end = 8.dp, bottom = 8.dp)) {
        Text(t.bonusLabel(), color = o.dim, fontSize = 13.sp)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TimerScreen() {
    LocalTick.current.value
    val o = LocalOit.current
    val core = OitApp.instance.core
    val t = core.timer
    val scale = core.settings.num("BREAK_TIME_SCALE")
    val fog = core.contract.fog()
    val outing = core.outing
    val away = core.away                       // 自由学习的外出: 什么都不限制 (MECHANICS 21.6)
    // 睡眠遮罩是页面内组件，不能让独立的确认窗留在它上面拦截起床操作。
    val sleeping = t.sleepState.collectAsState().value != null
    val currentId = (outing ?: away)?.id
    var askOuting by rememberSaveable(sleeping, currentId) { mutableStateOf(false) }
    var outingHours by rememberSaveable { mutableStateOf("2") }
    var endId by rememberSaveable(sleeping, currentId) { mutableStateOf<String?>(null) }
    // 外出按钮上的名字: 封闭式管理 = 上学, 工作 = 工作, 自由学习 = 外出
    val outingKind = (outing ?: away)?.mode?.ifEmpty { null } ?: core.behavior.mode()
    val outingName = when (outingKind) { "closed" -> "上学"; "work" -> "工作"; else -> "外出" }
    val phase = when {
        outing != null || away != null -> "free"
        t.focusPaused -> "idle"
        t.state == TState.RUNNING -> "study"
        t.state == TState.ON_BREAK -> "break"
        else -> "idle"
    }
    val ambient = o.ambientColor(phase)
    val (status, color) = when {
        outing != null -> tr("外出中 🚪") to if (o.isSerene) ambient else o.warn
        t.focusPaused -> tr("已暂停专注") to if (o.isSerene) ambient else o.dim
        t.state == TState.RUNNING -> tr("专注中…") to if (o.isSerene) ambient else o.accent
        t.state == TState.ON_BREAK -> tr("休息中 ☕") to if (o.isSerene) ambient else o.warn
        else -> tr("准备就绪") to if (o.isSerene) ambient else o.dim
    }
    val peers = peerLines()
    val hasOfflinePeer = outing == null && away == null &&
        OitApp.instance.sync?.deviceStates()?.any { !it.online } == true

    val cardShape = RoundedCornerShape(if (o.isSerene) OitRadii.lg else 18.dp)
    val cardBorder = if (o.isSerene) {
        androidx.compose.ui.graphics.lerp(o.hairline(), ambient, 0.22f)
    } else if (t.state == TState.RUNNING && !t.focusPaused && outing == null) {
        o.accent.copy(alpha = 0.35f)
    } else {
        o.border
    }

    Column(
        Modifier
            .fillMaxWidth()
            .then(
                if (o.isSerene) Modifier.background(
                    androidx.compose.ui.graphics.Brush.radialGradient(
                        colors = listOf(ambient.copy(alpha = 0.11f), androidx.compose.ui.graphics.Color.Transparent),
                    )
                ) else Modifier
            )
            .padding(horizontal = 20.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        // 主焦点计时卡片: 状态徽章 + 大号时间 + 精简次要统计行
        Box(
            Modifier
                .fillMaxWidth()
                .background(o.card, cardShape)
                .border(1.dp, cardBorder, cardShape)
                .padding(horizontal = if (o.isSerene) 24.dp else 22.dp, vertical = if (o.isSerene) 36.dp else 28.dp),
        ) {
            Column(
                Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                StatusBadge(status, color)
                Spacer(Modifier.height(18.dp))
                if (outing != null) {
                    val left = maxOf(0.0, secondsBetween(LocalDateTime.now(), outing.end))
                    Text(
                        fmtHm(left),
                        color = o.strong,
                        fontSize = 48.sp,
                        style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                        fontWeight = FontWeight.Bold,
                        letterSpacing = (-1).sp,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(Modifier.height(10.dp))
                    Dim(
                        tr("外出中 · 已经记录 {h} 小时", "h" to numText(core.behavior.recordedHours(outing))),
                        size = 13,
                    )
                } else when (t.state) {
                    TState.RUNNING -> if (fog) {
                        Text(
                            "???",
                            color = o.strong,
                            fontSize = 48.sp,
                            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                            fontWeight = FontWeight.Bold,
                            letterSpacing = 2.sp,
                            textAlign = TextAlign.Center,
                        )
                    } else {
                        // 黑雾: 预计休息时长和归零倒计时都能推出专注时长, 一起不显示.
                        val rate = t.focusRate                   // 阻滞: 合约内的那部分时间按 90% 增长
                        val m = core.contract.focusMinutes(t.startWall, t.elapsed)
                        Text(
                            "${f2(m)} min",
                            color = o.strong,
                            fontSize = 48.sp,
                            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                            fontWeight = FontWeight.Bold,
                            letterSpacing = (-1).sp,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(Modifier.height(10.dp))
                        val pauseLeft = t.focusPauseRemaining
                        if (pauseLeft != null) Dim(
                            tr("暂停中: 专注时间按 ×{r} 倒退 · 距归零结束 {t}",
                                "r" to numText(core.settings.num("PAUSE_REWIND")), "t" to fmtMs(pauseLeft)),
                            Modifier.padding(bottom = 4.dp),
                            size = 13,
                            color = o.warn,
                        )
                        val rem = computeF(m) * scale * core.contract.restFactor()
                        Dim(
                            if (rem > 0) tr("预计停止时的休息时长:  {m} 分钟", "m" to f2(rem))
                            else tr("预计休息时长: 0.00 分钟"),
                            size = 13,
                        )
                        if (rate < 1) Dim(
                            tr("阻滞: 合约内这段专注的时间按 {p}% 增长", "p" to Math.round(rate * 100)),
                            Modifier.padding(top = 4.dp),
                            size = 12,
                            color = o.warn,
                        )
                    }
                    TState.ON_BREAK -> {
                        val left = t.countdown
                        Text(
                            fmtMs(left),
                            color = o.strong,
                            fontSize = 48.sp,
                            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                            fontWeight = FontWeight.Bold,
                            letterSpacing = (-1).sp,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(Modifier.height(10.dp))
                        val s = kotlin.math.ceil(left).toLong()
                        var sub = tr("休息剩余 {m} 分 {s} 秒", "m" to s / 60, "s" to "%02d".format(s % 60))
                        if (t.contractRestOver) sub += "\n" + tr("暂停休息: 立即消耗所有的合约休息时间, 但是不对正常休息打折")
                        else if (core.contract.active && t.breakPre > 0) sub += "\n" + tr("合约前保存的休息时间: {t}", "t" to fmtMs(t.breakPre.toInt().toDouble()))
                        if (t.breakLocked) sub += "\n" + t.pauseBlock
                        Text(sub, color = o.dim, fontSize = 13.sp, lineHeight = 19.sp, textAlign = TextAlign.Center)
                    }
                    TState.IDLE -> {
                        Text(
                            "0.00 min",
                            color = o.strong,
                            fontSize = 48.sp,
                            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                            fontWeight = FontWeight.Bold,
                            letterSpacing = (-1).sp,
                            textAlign = TextAlign.Center,
                        )
                        if (t.breakCarry > 0 || t.autoRest > 0) Spacer(Modifier.height(10.dp))
                        if (t.breakCarry > 0) Dim(
                            tr("积攒的休息时间: {c}", "c" to fmtMs(t.breakCarry.toDouble())),
                            size = 13,
                        )
                        if (t.autoRest > 0) Dim(
                            tr("立即开始专注:先进行一次休息时间的折算"),
                            Modifier.padding(top = 4.dp),
                            size = 12,
                        )
                    }
                }
                Spacer(Modifier.height(22.dp))
                HorizontalDivider(color = o.border.copy(alpha = 0.7f), thickness = 1.dp)
                Spacer(Modifier.height(14.dp))
                // 精简次要统计行
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.Center,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        if (fog) tr("今日: ???") else tr("今日: {h} h", "h" to f1(core.dm.todayHours())),
                        color = o.accent,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold,
                        letterSpacing = 0.2.sp,
                    )
                }
                // 绑定的其他设备此刻的状态 (MECHANICS 15); 有设备离线时提醒离线的那段专注不会被记录 (8.4)
                if (peers.isNotEmpty() || outing != null || away != null || hasOfflinePeer) {
                    Spacer(Modifier.height(10.dp))
                    Column(
                        Modifier.fillMaxWidth(),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(3.dp),
                    ) {
                        for (line in peers) {
                            Text(line, color = o.dim, fontSize = 12.sp, textAlign = TextAlign.Center)
                        }
                        if (outing != null || away != null) {
                            Text(
                                tr("🚪 外出中: 其他设备离线不影响专注和合约."),
                                color = o.warn, fontSize = 12.sp, textAlign = TextAlign.Center,
                            )
                        } else if (hasOfflinePeer) {
                            Text(
                                tr("⚠ 有设备离线: 离线的这段时间专注不会被记录."),
                                color = o.warn, fontSize = 12.sp, textAlign = TextAlign.Center,
                            )
                        }
                    }
                }
            }
        }

        // 根据当前状态动态呈现可用操作，保持计时器页安静留白。
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            val busy = outing != null || away != null
            val outingBtnText = when (outingName) {
                "上学" -> if (busy) tr("🚪  结束上学") else tr("🚪  上学")
                "工作" -> if (busy) tr("🚪  结束工作") else tr("🚪  工作")
                else -> if (busy) tr("🚪  结束外出") else tr("🚪  外出")
            }
            if (outing != null) {
                PrimaryHeroButton(outingBtnText, modifier = Modifier.fillMaxWidth()) { endId = currentId }
            } else {
                val locked = t.breakLocked
                when (t.state) {
                    TState.RUNNING -> {
                        if (t.focusPaused) {
                            PrimaryHeroButton(tr("▶  继续专注"), modifier = Modifier.fillMaxWidth()) { t.toggleFocusPause() }
                            SecondaryHeroButton(tr("■  结束专注"), modifier = Modifier.fillMaxWidth()) { t.onAction() }
                        } else {
                            PrimaryHeroButton(tr("■  结束专注"), modifier = Modifier.fillMaxWidth()) { t.onAction() }
                            SecondaryHeroButton(tr("⏸  暂停专注"), modifier = Modifier.fillMaxWidth()) { t.toggleFocusPause() }
                        }
                    }
                    TState.ON_BREAK -> {
                        if (!locked) {
                            PrimaryHeroButton(
                                tr("■  结束休息"),
                                modifier = Modifier.fillMaxWidth(),
                            ) { t.onBreakButton() }
                            SecondaryHeroButton(
                                tr("▶  开始专注"),
                                modifier = Modifier.fillMaxWidth(),
                                mark = prescriptMark("focus"),
                            ) { t.onAction() }
                        }
                    }
                    TState.IDLE -> {
                        PrimaryHeroButton(
                            tr("▶  开始专注"),
                            modifier = Modifier.fillMaxWidth(),
                            mark = prescriptMark("focus"),
                        ) { t.onAction() }
                        if (t.breakCarry > 0) {
                            SecondaryHeroButton(
                                tr("☕  开始休息"),
                                modifier = Modifier.fillMaxWidth(),
                                mark = prescriptMark("break"),
                            ) { t.onBreakButton() }
                        }
                        if (!core.contract.active || busy) {
                            var more by rememberSaveable { mutableStateOf(false) }
                            if (!busy) SubtleActionButton(tr(if (more) "收起 ▴" else "更多 ▾")) { more = !more }
                            if (more || busy) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                if (!core.contract.active) SubtleActionButton(
                                    tr("😴  睡眠"),
                                    modifier = Modifier.weight(1f),
                                ) {
                                    t.startSleep().let { err -> if (err.isNotEmpty()) core.toast(err, "warn") }
                                }
                                SubtleActionButton(
                                    outingBtnText,
                                    modifier = Modifier.weight(1f),
                                ) { if (busy) endId = currentId else askOuting = true }
                            }
                        }
                    }
                }
            }
        }
    }
    if (askOuting && !sleeping && currentId == null) {
        AlertDialog(
            onDismissRequest = { askOuting = false },
            title = { Text(when (outingName) { "上学" -> tr("🚪  上学"); "工作" -> tr("🚪  工作"); else -> tr("🚪  外出") }) },
            text = {
                Column {
                    Text(tr("持续多少小时?"))
                    OutlinedTextField(outingHours, { outingHours = it.filter(Char::isDigit).take(3) },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
                }
            },
            confirmButton = {
                TextButton({
                    val h = outingHours.toIntOrNull()
                    if (h == null) { core.toast(tr("请填写整数小时."), "warn"); return@TextButton }
                    val err = core.startOuting(h)
                    if (err.isNotEmpty()) { core.toast(err, "warn"); return@TextButton }
                    askOuting = false
                }) { Text(when (outingName) { "上学" -> tr("开始上学"); "工作" -> tr("开始工作"); else -> tr("开始外出") }, color = o.accent) }
            },
            dismissButton = { TextButton({ askOuting = false }) { Text(tr("取消"), color = o.dim) } },
            containerColor = o.bg,
        )
    }
    val cur = outing ?: away
    if (!sleeping && cur != null && endId == cur.id) {
        Confirm(tr("结束外出?"),
            if (cur.isFree) tr("现在结束外出吗?")
            else tr("已经记录了 {h} 小时. 现在结束外出吗?", "h" to numText(core.behavior.recordedHours(cur))),
            true, { endId = null }) {
            endId = null
            if (t.sleepSince == null && core.behavior.current()?.id == cur.id) core.stopOuting()
        }
    }
}

// ════════════════ Network 页 (MECHANICS 2) ════════════════

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun NetScreen() {
    LocalTick.current.value
    val o = LocalOit.current
    val core = OitApp.instance.core
    val n = core.net
    val qm = core.settings.num("QUICK_MULTIPLIER")
    var minutes by rememberSaveable { mutableStateOf("15") }
    var reason by rememberSaveable { mutableStateOf("") }
    var ask by rememberSaveable { mutableStateOf("") }      // quick / loan / upgrade
    // 状态后面写上当前的断网方式 (代理-全屏蔽 (Proxy block-all) / 代理 - 规则过滤)
    val mode = "  ·  " + core.settings.display("NET_MODE", core.netMode())
    val (badgeText, badgeColor) = when (n.mode) {
        "pending" -> tr("冷静期中 —— 仍可取消") + mode to o.warn
        "online" -> tr("联网中") + mode to o.success
        else -> tr("离线") + mode to o.dim
    }
    val fieldColors = OutlinedTextFieldDefaults.colors(
        focusedBorderColor = o.accent,
        unfocusedBorderColor = o.border,
        focusedLabelColor = o.accent,
        unfocusedLabelColor = o.dim,
        cursorColor = o.accent,
        focusedTextColor = o.text,
        unfocusedTextColor = o.text,
    )

    Column(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        // 顶部工具条: 文件通道右对齐更轻巧, 不打断主状态焦点
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            FileChannelButton()                       // 文件通道 (MECHANICS 15.6)
        }

        // 主状态卡片: 徽章 + 大号状态/倒计时 + 简洁进度与额度行
        Box(
            Modifier
                .fillMaxWidth()
                .background(o.card, RoundedCornerShape(18.dp))
                .border(1.dp, if (n.mode == "online") o.success.copy(alpha = 0.35f) else o.border, RoundedCornerShape(18.dp))
                .padding(horizontal = 20.dp, vertical = 24.dp),
        ) {
            // 开发者模式在界面上不显示: 照常显示成离线
            Column(Modifier.fillMaxWidth()) {
                StatusBadge(badgeText, badgeColor)
                Spacer(Modifier.height(14.dp))
                when (n.mode) {
                    "pending" -> n.pending?.let { p ->
                        Text(
                            fmtMs((p.at - System.currentTimeMillis()) / 1000.0),
                            color = o.strong,
                            fontSize = 42.sp,
                            fontWeight = FontWeight.Bold,
                            letterSpacing = (-1).sp,
                        )
                        Spacer(Modifier.height(4.dp))
                        val at = LocalDateTime.ofInstant(Instant.ofEpochMilli(p.at), ZoneId.systemDefault()).format(Fmt.HM)
                        Dim(tr("已申请 {m} 分钟 · {at} 联网", "m" to p.minutes, "at" to at), size = 13)
                    }
                    "online" -> {
                        Text(
                            fmtMs(n.grantLeft),
                            color = o.strong,
                            fontSize = 42.sp,
                            fontWeight = FontWeight.Bold,
                            letterSpacing = (-1).sp,
                        )
                        if (n.grantQuick) {
                            Spacer(Modifier.height(4.dp))
                            Dim(tr("⚡ 快速访问 ×{a}", "a" to numText(n.grantRate)), size = 13, color = o.warn)
                        }
                    }
                    else -> {
                        Text(
                            tr("剩余 {t}", "t" to fmtHm(n.remaining)),
                            color = o.strong,
                            fontSize = 40.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        if (n.remaining < 60) {
                            Spacer(Modifier.height(4.dp))
                            Dim(tr("今日额度已用完，明日恢复。"), size = 13, color = o.warn)
                        }
                    }
                }
                if (n.mode == "offline") {
                    val total = maxOf(1.0, n.todayTotal)
                    Spacer(Modifier.height(20.dp))
                    LinearProgressIndicator(
                        progress = { (n.quotaUsed / total).toFloat().coerceIn(0f, 1f) },
                        color = o.accent,
                        trackColor = o.border.copy(alpha = 0.75f),
                        strokeCap = StrokeCap.Round,
                        modifier = Modifier.fillMaxWidth().height(7.dp).clip(RoundedCornerShape(999.dp)),
                    )
                    Spacer(Modifier.height(10.dp))
                    Text(
                        tr("已用 {used} / {total}　·　快速访问 {quick}",
                            "used" to fmtHm(n.quotaUsed), "total" to fmtHm(n.todayTotal),
                            "quick" to fmtHm(n.quickLeft)),
                        color = o.accent,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 12.sp,
                        lineHeight = 18.sp,
                    )
                }
                val bits = mutableListOf<String>()
                val mult = n.quotaMultiplier
                if (kotlin.math.abs(mult - 1.0) > 1e-9) bits.add(tr("今天的联网倍率 ×{m}: 每日额度 {base} → 今天 {quota}",
                    "m" to numText(mult), "base" to fmtHm(core.settings.num("DAILY_LIMIT")), "quota" to fmtHm(n.limit)))
                if (kotlin.math.abs(n.outingFactor - 1.0) > 1e-9) bits.add(tr("外出: 今天只能用总额度的 {p}% (总额度 {full} → 能用 {total})",
                    "p" to numText(n.outingFactor * 100), "full" to fmtHm(n.fullTotal), "total" to fmtHm(n.todayTotal)))
                if (n.outingCooldown < 1.0) bits.add(tr("外出中: 联网冷静期 ×{f}", "f" to numText(n.outingCooldown)))
                if (n.bonusAll > 0) bits.add(tr("今天已借 {bonus},明天将扣 {cost}(明天剩余 {left})",
                    "bonus" to fmtHm(n.bonusAll), "cost" to fmtHm(n.tomorrowUsedAll), "left" to fmtHm(n.tomorrowRemaining)))
                if (n.debtAll > 0) bits.add(tr("今天要先还昨天借的 {debt}", "debt" to fmtHm(n.debtAll)))
                if (n.giftAll > 0) bits.add(tr("今天合约奖励的联网额度 {t}", "t" to fmtHm(n.giftAll)))
                if (bits.isNotEmpty()) {
                    Spacer(Modifier.height(14.dp))
                    HorizontalDivider(color = o.border.copy(alpha = 0.65f), thickness = 1.dp)
                    Spacer(Modifier.height(10.dp))
                    Text(bits.joinToString("\n"), color = o.warn, fontSize = 12.sp, lineHeight = 18.sp)
                }
            }
        }

        when (n.mode) {
            "offline" -> if (n.remaining >= 60 || n.quickLeft >= 60 || n.loanLeft >= 60) {
                // 申请表单收拢为一张规整的输入卡片
                Column(
                    Modifier
                        .fillMaxWidth()
                        .background(o.card, RoundedCornerShape(16.dp))
                        .border(1.dp, o.border, RoundedCornerShape(16.dp))
                        .padding(horizontal = 18.dp, vertical = 18.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    OutlinedTextField(
                        minutes,
                        { minutes = it.filter(Char::isDigit).take(4) },
                        label = { Text(tr("分钟")) },
                        singleLine = true,
                        shape = RoundedCornerShape(10.dp),
                        colors = fieldColors,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        reason,
                        { reason = it },
                        label = { Text(tr("理由")) },
                        singleLine = true,
                        shape = RoundedCornerShape(10.dp),
                        colors = fieldColors,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                // 申请主按钮独占整行, 高危/快捷动作并排居次
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (n.remaining >= 60) PrimaryHeroButton(
                        tr("📨  提交申请(需冷静期)"),
                        enabled = n.remaining >= 60,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        if (core.netRequest(minutes, reason)) reason = ""
                    }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        if (n.quickLeft >= 60) SecondaryHeroButton(
                            tr("⚡  快速访问(×{a})", "a" to numText(qm)),
                            enabled = n.quickLeft >= 60,
                            modifier = Modifier.weight(1f).height(44.dp),
                        ) {
                            if (core.netPrecheck(minutes, reason, loan = false) != null) ask = "quick"
                        }
                        if (n.loanLeft >= 60) DangerButton(
                            tr("💳  紧急借贷"),
                            enabled = n.loanLeft >= 60,
                            modifier = Modifier.weight(1f).height(44.dp),
                        ) {
                            if (core.netPrecheck(minutes, reason, loan = true) != null) ask = "loan"
                        }
                    }
                }
            }
            "pending", "online" -> Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                PrimaryHeroButton(
                    if (n.mode == "pending") tr("✕  取消申请") else tr("■  结束本次会话"),
                    modifier = Modifier.fillMaxWidth(),
                ) { core.netCtrl() }
                if (n.mode == "pending" && n.pending?.quick == false) {
                    DangerButton(
                        tr("⚡  改为快速访问(×{a})", "a" to numText(qm)),
                        modifier = Modifier.fillMaxWidth().height(44.dp),
                    ) {
                        val pending = n.pending?.takeUnless { it.quick } ?: return@DangerButton
                        val err = n.canQuick(pending.minutes.toDouble())
                        if (err != null) core.toast(err, "warn") else ask = "upgrade"
                    }
                }
            }
        }
    }
    when (ask) {
        "quick" -> Confirm(tr("快速访问"), tr("快速访问跳过冷静期立刻联网,额度按 ×{a} 消耗.", "a" to numText(qm)), true,
            { ask = "" }) { if (core.netQuick(minutes.toInt(), reason)) reason = "" }
        "loan" -> Confirm(tr("紧急借贷"), tr("紧急借贷不会联网,只会给今天加额度;明天扣 {b} 倍.", "b" to numText(core.settings.num("LOAN_RATE"))),
            true, { ask = "" }) { if (core.netLoan(minutes.toInt(), reason)) reason = "" }
        "upgrade" -> Confirm(tr("快速访问"), tr("立刻结束冷静期并联网?额度按 ×{a} 消耗.", "a" to numText(qm)), true,
            { ask = "" }) { core.netUpgrade() }
    }
}
