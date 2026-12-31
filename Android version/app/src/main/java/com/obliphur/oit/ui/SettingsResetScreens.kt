package com.obliphur.oit.ui

import android.app.AlarmManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings as SysSettings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.withFrameNanos
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.foundation.clickable
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.Cfg
import com.obliphur.oit.core.Kind
import com.obliphur.oit.core.Schema
import com.obliphur.oit.core.Spec
import com.obliphur.oit.core.StageResult
import com.obliphur.oit.core.fmtHm
import com.obliphur.oit.core.tr
import com.obliphur.oit.service.AppUsage
import com.obliphur.oit.service.OitVpnService
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime

// ════════════════ Settings 页 (MECHANICS 1) ════════════════

private const val FOCUS_TITLE = "专注确认提醒（还在吗）"
private data class SettingHit(val page: String, val key: String, val label: String, val aliases: String = "")

private fun settingIndex(theme: String, setup: Boolean, sync: Boolean) = buildList {
    for ((page, _) in Schema.PAGES) {
        val (opts, nums) = Schema.pageSpecs(page, theme)
        for (spec in opts + nums) {
            val aliases = when (spec.key) {
                "PAUSE_REWIND" -> "暂停专注 专注暂停 回退 倒扣"
                "BREAK_CARRY_RATE" -> "休息暂停 暂停休息 结余"
                "BREAK_WARN_ENABLED" -> "休息提醒 剩余一分钟 倒计时 提示"
                "BREAK_SOUND" -> "休息提醒 提示音 铃声"
                "HOUR_LOG_ENABLED" -> "整点提醒 每小时提醒"
                "CHIME_WAV" -> "整点提醒 报时 铃声"
                "FILTER_MODE" -> "规则 黑名单 白名单"
                else -> ""
            }
            add(SettingHit(page, spec.key, spec.label, aliases))
        }
    }
    add(SettingHit("timer", "focus.check", FOCUS_TITLE, "专注提醒 确认窗 超时 FOCUS_CHECK_EVERY FOCUS_CHECK_GRACE"))
    if (setup) add(SettingHit("basic", "setup", "结束配置期"))
    add(SettingHit("basic", "toolbox", "工具箱", "Orchestra 手机端 办公室 排练楼"))
    if (sync) add(SettingHit("basic", "sync", "设备同步", "绑定 设备地址"))
    add(SettingHit("basic", "reset", "重置并清除数据", "重置 清空 卸载 RESET"))
    add(SettingHit("basic", "update", "更新", "版本"))
    add(SettingHit("basic", "basic", "后台运行", "权限 电池优化 自启动"))
    add(SettingHit("net", "net", "VPN", "权限"))
    if (Build.VERSION.SDK_INT >= 31) add(SettingHit("log", "log", "准点提醒", "精确闹钟 整点提醒"))
    add(SettingHit("window", "window", "使用情况访问权限"))
    add(SettingHit("record", "record", "录像文件", "录屏 摄像头"))
    add(SettingHit("comm", "comm", "人设管理", "人设 伴侣 头像 我的身份背景"))
    add(SettingHit("comm", "comm_adv", "高级参数", "解答图片 主动发起 主动谈话语言 日程跟随 情景房间"))
    add(SettingHit("alarm", "alarm", "闹钟", "铃声 音量 时间"))
    add(SettingHit("extra", "voice", "AI 语音"))
    add(SettingHit("extra", "music", "音乐引擎"))
    add(SettingHit("extra", "obsidian", "Obsidian"))
    add(SettingHit("models", "api", "新增/修改 AI 配置"))
    add(SettingHit("models", "main", "默认模型"))
    add(SettingHit("models", "ocr", "识字模型"))
    add(SettingHit("models", "review", "评判模型"))
    add(SettingHit("models", "memory", "记忆整理模型"))
}

@Composable
private fun SettingSearch(theme: String, setup: Boolean, select: (SettingHit?) -> Unit) {
    val o = LocalOit.current
    val focus = LocalFocusManager.current
    val sync = OitApp.instance.sync != null
    val items = remember(theme, setup, sync) { settingIndex(theme, setup, sync) }
    val pages = remember { Schema.PAGES.toMap() + ("models" to "模型") }
    var query by remember { mutableStateOf("") }
    OutlinedTextField(
        query,
        { select(null); query = it },
        singleLine = true,
        shape = RoundedCornerShape(if (o.isSerene) OitRadii.lg else 12.dp),
        colors = OutlinedTextFieldDefaults.colors(
            focusedBorderColor = o.accent,
            unfocusedBorderColor = o.hairline(),
            focusedContainerColor = o.card,
            unfocusedContainerColor = o.card,
            cursorColor = o.accent,
            focusedTextColor = o.text,
            unfocusedTextColor = o.text,
        ),
        modifier = Modifier.fillMaxWidth(),
        placeholder = { Text("搜索全部设置", color = o.dim) },
        trailingIcon = {
            if (query.isNotEmpty()) TextButton({ query = "" }) { Text("清空", color = o.dim) }
        })
    if (query.isBlank()) return
    val matches = remember(query, items) {
        val words = query.trim().split(Regex("\\s+"))
        items.filter { hit ->
            val text = "${pages[hit.page]} ${hit.label} ${hit.key} ${hit.aliases}"
            words.all { text.contains(it, ignoreCase = true) }
        }
    }
    if (matches.isEmpty()) Dim("未找到相关设置", Modifier.padding(horizontal = 4.dp, vertical = 2.dp))
    else androidx.compose.runtime.key(query) {
        Column(
            Modifier
                .fillMaxWidth()
                .background(o.card, RoundedCornerShape(if (o.isSerene) OitRadii.md else 12.dp))
                .border(1.dp, o.edge(), RoundedCornerShape(if (o.isSerene) OitRadii.md else 12.dp))
                .heightIn(max = 240.dp)
                .verticalScroll(rememberScrollState()),
        ) {
            matches.forEachIndexed { idx, hit ->
                Text(
                    "${pages[hit.page]}  ›  ${hit.label}" + (Schema.BY_KEY[hit.key]?.let {
                        "　·　" + OitApp.instance.core.settings.display(it.key)
                    } ?: ""),
                    color = o.text,
                    fontSize = 14.sp,
                    modifier = Modifier.fillMaxWidth().clickable {
                        focus.clearFocus(); query = ""; select(hit)
                    }.padding(horizontal = 14.dp, vertical = 12.dp),
                )
                if (idx < matches.lastIndex) HorizontalDivider(color = o.border.copy(alpha = 0.6f), thickness = 1.dp)
            }
        }
    }
}

/** 横向可滚动的轻量分类标签栏, 减少设置页顶部的换行堆叠感. */
@Composable
private fun SettingsTabStrip(options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit) {
    val o = LocalOit.current
    Row(
        Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState())
            .background(o.card, RoundedCornerShape(if (o.isSerene) OitRadii.sm else 12.dp))
            .border(1.dp, o.hairline(), RoundedCornerShape(if (o.isSerene) OitRadii.sm else 12.dp))
            .padding(4.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        for ((value, label) in options) {
            val on = value == selected
            Text(
                label,
                color = if (on) (if (o.isSerene) o.accent else o.onAccent) else o.dim,
                fontSize = 13.sp,
                fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
                maxLines = 1,
                modifier = Modifier
                    .background(if (on) (if (o.isSerene) o.wash(0.14f) else o.accent) else androidx.compose.ui.graphics.Color.Transparent, RoundedCornerShape(if (o.isSerene) OitRadii.xs else 8.dp))
                    .clickable { onSelect(value) }
                    .padding(horizontal = 14.dp, vertical = 8.dp),
            )
        }
    }
}

/** 舒适留白的设置卡片容器. */
@Composable
private fun SettingsCard(
    modifier: Modifier = Modifier,
    border: androidx.compose.ui.graphics.Color? = null,
    bg: androidx.compose.ui.graphics.Color? = null,
    content: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit,
) {
    val o = LocalOit.current
    Column(
        modifier
            .fillMaxWidth()
            .background(bg ?: o.card, RoundedCornerShape(if (o.isSerene) OitRadii.md else 14.dp))
            .border(1.dp, border ?: o.hairline(), RoundedCornerShape(if (o.isSerene) OitRadii.md else 14.dp))
            .padding(horizontal = if (o.isSerene) 16.dp else 18.dp, vertical = if (o.isSerene) 16.dp else 16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        content = content,
    )
}

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
private fun Target(active: Boolean, content: @Composable () -> Unit) {
    val o = LocalOit.current
    val requester = remember { BringIntoViewRequester() }
    var highlight by remember(active) { mutableStateOf(active) }
    if (active) LaunchedEffect(requester) {
        withFrameNanos { }
        requester.bringIntoView()
        kotlinx.coroutines.delay(3000)
        highlight = false
    }
    val modifier = Modifier.fillMaxWidth().bringIntoViewRequester(requester)
    Column(
        if (highlight) {
            if (o.isSerene) modifier.background(o.wash(0.11f), RoundedCornerShape(OitRadii.md))
            else modifier.border(2.dp, o.accent, RoundedCornerShape(14.dp))
        } else modifier,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) { content() }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(tab: String, setTab: (String) -> Unit, act: MainActivity, drawerClosed: Boolean = true) {
    val dataVersion by OitApp.instance.version.collectAsState()
    var minuteTick by remember { mutableIntStateOf(0) }
    LaunchedEffect(Unit) { while (true) { kotlinx.coroutines.delay(60_000); minuteTick++ } }
    remember(dataVersion, minuteTick) { LocalDateTime.now() }      // 每分钟重算一次倒计时, 不再跟着每秒 tick 整页重组
    val o = LocalOit.current
    val core = OitApp.instance.core
    val s = core.settings
    // 各页独立保留草稿；保存仍只清空当前页。
    val drafts = remember { Schema.PAGES.associate { it.first to mutableStateMapOf<String, String>() } }
    val edits = drafts[tab] ?: remember(tab) { mutableStateMapOf<String, String>() }
    var onlyChanged by rememberSaveable(tab) { mutableStateOf(false) }
    var destination by remember { mutableStateOf<SettingHit?>(null) }
    if (tab == "toolbox" || tab == "orchestra") {
        ToolboxScreen(act, tab, drawerClosed, setTab) {
            destination = SettingHit("basic", "sync", "设备同步")
            setTab("basic")
        }
        return
    }
    val target = destination?.takeIf { it.page == tab }?.key
    var aiSettings by remember { mutableStateOf(false) }
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        SettingSearch(s.str("THEME"), s.inSetup()) { onlyChanged = false; destination = it; if (it != null) setTab(it.page) }
        SettingsTabStrip((Schema.PAGES.map { (k, label) ->
            val n = s.pending.keys.count { Schema.BY_KEY[it]!!.page == k }
            k to (tr(label) + if (n > 0) " ⏳$n" else "")
        } + ("models" to tr("模型"))), tab) { destination = null; setTab(it) }

        if (tab == "models") {
            var modelRevision by remember { mutableIntStateOf(0) }
            val comm = core.comm
            val modelCfg = remember(modelRevision, comm.aiRevision) { comm.aiConfig() }
            if (aiSettings) AiSettingsDialog { aiSettings = false; comm.bumpAiRevision(); modelRevision++ }
            val allRoles = listOf(
                "main" to "默认模型",
                "ocr" to "识字",
                "review" to "评判",
                "memory" to "记忆整理",
            )
            val secondaryRoles = allRoles.drop(1)
            val overridden = secondaryRoles.filter { modelCfg.taskAssign[it.first].orEmpty().isNotEmpty() }
            val following = secondaryRoles.filter { modelCfg.taskAssign[it.first].orEmpty().isEmpty() }
            var showMoreModels by rememberSaveable { mutableStateOf(false) }
            LaunchedEffect(target) {
                if (target != null && following.any { it.first == target }) showMoreModels = true
            }
            SettingsCard {
                Target(target == "api") {
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(bottom = 8.dp)) {
                        Text(tr("AI 模型配置"), fontWeight = FontWeight.Bold, color = o.text, fontSize = 15.sp, modifier = Modifier.weight(1f))
                        PlainButton(tr("管理配置")) { aiSettings = true }
                    }
                }
                val visibleRoles = listOf(allRoles.first()) + overridden + if (showMoreModels) following else emptyList()
                visibleRoles.forEachIndexed { idx, (role, title) ->
                    if (idx > 0) HorizontalDivider(color = o.border.copy(alpha = 0.55f), thickness = 1.dp, modifier = Modifier.padding(vertical = 8.dp))
                    Target(target == role) {
                        ModelAssignmentItem(role, title, modelCfg, modelRevision, comm.aiRevision) {
                            comm.bumpAiRevision(); modelRevision++
                        }
                    }
                }
                if (following.isNotEmpty()) {
                    HorizontalDivider(color = o.border.copy(alpha = 0.55f), thickness = 1.dp, modifier = Modifier.padding(top = 8.dp))
                    Row(
                        Modifier.fillMaxWidth().clickable { showMoreModels = !showMoreModels }.padding(top = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            if (showMoreModels) tr("▾ 收起更多模型（{n}）", "n" to following.size)
                            else tr("▸ 更多模型（{n}）", "n" to following.size),
                            color = o.accent,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }
            }
            return@Column
        }

        val (allOpts, allNums) = Schema.pageSpecs(tab, s.str("THEME"))
        fun changed(spec: Spec) = s.raw(spec.key) != spec.default || spec.key in s.pending || spec.key in edits
        val opts = allOpts.filter { !onlyChanged || changed(it) }
        val nums = allNums.filter { !onlyChanged || changed(it) }
        if (allOpts.isNotEmpty() || allNums.isNotEmpty()) {
            PlainButton(if (onlyChanged) "显示全部" else "只看已修改") { onlyChanged = !onlyChanged }
            if (onlyChanged && opts.isEmpty() && nums.isEmpty()) Dim("本页没有已修改项")
        }
        if (!onlyChanged && tab == "basic") {
            if (s.inSetup()) Target(target == "setup") { SettingsCard(border = o.accent) {
                var ask by remember { mutableStateOf(false) }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(tr("⏳  配置期"), fontWeight = FontWeight.Bold, color = o.text, modifier = Modifier.weight(1f))
                    PlainButton(tr("结束配置期")) { ask = true }
                }
                val left = s.setupLeftSeconds()
                Dim(tr("还剩 {d} 天 {h} 小时 {m} 分: 所有修改立即生效.", "d" to left / 86400, "h" to (left % 86400) / 3600,
                    "m" to (left % 3600) / 60), size = 13)
                if (ask) Confirm(tr("结束配置期"), tr("结束后每次修改都要等 48 小时,不能撤销."), true, { ask = false }) {
                    core.endSetupPeriod()
                }
            } }
            Target(target == "toolbox") {
                SettingsCard(Modifier.clickable { setTab("toolbox") }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("工具箱", fontWeight = FontWeight.Bold, color = o.text)
                            Dim("Orchestra 手机端 · 需连接 PC", size = 13)
                        }
                        Text("进入 ›", color = o.accent)
                    }
                }
            }
            if (OitApp.instance.sync != null) Target(target == "sync") { SyncCard() }
        }

        if (tab == "net" && (!onlyChanged || opts.any { it.key == "FILTER_MODE" })) Target(target == "FILTER_MODE") { RulesCard() }
        if (!onlyChanged && tab == "timer") Target(target == "focus.check") {
            SettingsCard {
                Text(FOCUS_TITLE, fontWeight = FontWeight.Bold, color = o.text)
                Text("普通专注每 ${(Cfg.FOCUS_CHECK_EVERY / 60).toInt()} 分钟一次，合约专注每 40–60 分钟一次。" +
                    "${(Cfg.FOCUS_CHECK_GRACE / 60).toInt()} 分钟内未确认将自动结束专注。", color = o.dim, fontSize = 13.sp, lineHeight = 19.sp)
            }
        }
        for (spec in opts.filter { it.key != "FILTER_MODE" }) {
            Target(target == spec.key) { OptionRow(spec, edits) }
        }
        if (!onlyChanged) PageExtras(tab, act, target)
        if (!onlyChanged && tab == "comm") CommSettings(target)
        if (!onlyChanged && tab == "extra") ExtraSettings(target)
        if (!onlyChanged && tab == "alarm") Target(target == "alarm") { AlarmSettings() }
        if (nums.isNotEmpty()) {
            val regularNums = nums.filter { it.group == null }
            if (regularNums.isNotEmpty()) {
                Text(tr("数值"), color = o.dim, fontWeight = FontWeight.SemiBold, fontSize = 13.sp,
                    modifier = Modifier.padding(top = 6.dp, start = 4.dp))
                SettingsCard {
                    regularNums.forEachIndexed { idx, spec ->
                        Target(target == spec.key) { NumRow(spec, edits) }
                        if (idx < regularNums.lastIndex) HorizontalDivider(color = o.border.copy(alpha = 0.55f), thickness = 1.dp)
                    }
                }
            }
            val week = nums.filter { it.group == "weekday" }
            if (week.isNotEmpty()) {
                Text(tr("按星期调整联网额度"), color = o.dim, fontWeight = FontWeight.SemiBold, fontSize = 13.sp,
                    modifier = Modifier.padding(top = 6.dp, start = 4.dp))
                val today = LocalDate.now().dayOfWeek
                SettingsCard {
                    week.forEachIndexed { idx, spec ->
                        val dow = DayOfWeek.of(Cfg.WEEKDAY_KEYS.indexOf(spec.key) + 1)
                        val quota = s.num("DAILY_LIMIT") * s.num(spec.key)
                        Target(target == spec.key) {
                            NumRow(spec, edits, short = true,
                                note = "= ${fmtHm(quota)}" + if (dow == today) "  ◂ " + tr("今天") else "")
                        }
                        if (idx < week.lastIndex) HorizontalDivider(color = o.border.copy(alpha = 0.55f), thickness = 1.dp)
                    }
                }
            }
            // 日常: 周一到周日的睡觉时间 (MECHANICS 19)
            val sleep = nums.filter { it.group == "sleep" }
            if (sleep.isNotEmpty()) {
                Text(tr("🌙  睡觉时间"), color = o.dim, fontWeight = FontWeight.SemiBold, fontSize = 13.sp,
                    modifier = Modifier.padding(top = 6.dp, start = 4.dp))
                SettingsCard {
                    sleep.forEachIndexed { idx, spec ->
                        Target(target == spec.key) { NumRow(spec, edits, short = true) }
                        if (idx < sleep.lastIndex) HorizontalDivider(color = o.border.copy(alpha = 0.55f), thickness = 1.dp)
                    }
                }
            }
        }
        val delayedOnPage = Schema.ALL.any { it.page == tab && it.delayed }
        if (delayedOnPage) FlowRow(
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
        ) {
            AccentButton(tr("💾 保存本页修改"), modifier = Modifier.height(44.dp)) { savePage(tab, edits) }
            if (s.pending.isNotEmpty()) PlainButton(tr("✕ 取消全部待生效修改"), modifier = Modifier.height(44.dp)) {
                val n = s.cancelAll()
                core.toast(tr("已取消 {n} 项待生效修改.", "n" to n)); core.changed()
            }
        }
        // 作者的话: 设置冷静期的理念 (MECHANICS 1.1)
        if (!onlyChanged && tab == "basic") {
            Flavor(tr("在设计预期上 只要不是有绝对的正当理由 应该很少有改变能坚持过48h的等待期.\n这是一个理智与本能的抗争的常见结果.\n这个软件的一个理念就是放大理智优势,保留本能空间.") +
                "\n\n" + tr("'放松'方向的改变会被限制,是在希望未来的某一刻,理智只需要占据短暂的上风,就能阻止这个进程.\n为什么'收紧'也需要限制?作者希望用户不要竭泽而渔.你可能想到多的一个小时学习时间有多有价值 但是可能想不到少的一个小时休息时间会对心理健康有多大的压力.所以请在这一段时间好好考虑少的时间/禁用某些关键网站会对你的生活有什么影响.") +
                "\n\n" + tr("如果你很有动力,试试合约!"),
                Modifier.padding(top = 12.dp))
            Target(target == "reset") {
                SettingsCard(border = o.danger.copy(alpha = 0.55f), bg = o.dangerBg) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(tr("重置并清除数据"), fontWeight = FontWeight.Bold, color = o.danger, modifier = Modifier.weight(1f))
                        DangerButton(tr("打开")) { OitApp.instance.navRequests.tryEmit("reset") }
                    }
                }
            }
        }
    }
}

@Composable
private fun ModelAssignmentItem(role: String, title: String, cfg: com.obliphur.oit.ai.AiConfig, revision: Int, aiRev: Int, changed: () -> Unit) {
    val o = LocalOit.current
    val ids = if (role == "main") cfg.order else listOf("") + cfg.order
    var selected by remember(revision, aiRev, role) { mutableStateOf(if (role == "main") cfg.provider else cfg.taskAssign[role].orEmpty()) }
    var open by remember { mutableStateOf(false) }
    val label = if (selected.isEmpty()) tr("跟随默认模型") else
        "${cfg.configName(selected)} · ${cfg.profile(selected).model.ifEmpty { "—" }}"
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(tr(title), fontWeight = FontWeight.SemiBold, color = o.text, fontSize = 14.sp)
            Text(label, color = if (selected.isEmpty()) o.dim else o.accent, fontSize = 12.sp)
        }
        androidx.compose.foundation.layout.Box {
            PlainButton(tr("修改")) { open = true }
            DropdownMenu(open, { open = false }) {
                for (id in ids) {
                    val name = if (id.isEmpty()) tr("跟随默认模型") else cfg.configName(id)
                    DropdownMenuItem(text = { Text(name, color = o.text) }, onClick = {
                        selected = id
                        if (role == "main") {
                            if (cfg.setActive(id)) cfg.assign.clear()
                        } else cfg.assignTask(role, id)
                        cfg.save()
                        open = false
                        changed()
                        OitApp.instance.core.changed()
                    })
                }
            }
        }
    }
}

/** 设置 → 额外功能: AI 语音与统一组件管理。 */
@Composable
private fun ExtraSettings(target: String?) {
    Target(target == "voice") { VoiceSettingsCard() }
    ComponentsManagerCard(target)
}

@Composable
private fun ComponentsManagerCard(target: String?) {
    val ctx = LocalContext.current
    val o = LocalOit.current
    val installer = OitApp.instance.musicEngine
    var state by remember { mutableStateOf(installer.state) }
    var error by remember { mutableStateOf(installer.error) }
    var expanded by rememberSaveable { mutableStateOf("") }
    val lifecycle = LocalLifecycleOwner.current
    LaunchedEffect(installer, lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                state = installer.state
                error = installer.error
                kotlinx.coroutines.delay(500)
            }
        }
    }
    LaunchedEffect(target) {
        if (target == "music" || target == "obsidian") expanded = target
    }
    fun openObsidian(download: Boolean) {
        try {
            ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(if (download) "https://obsidian.md/download" else "obsidian://open")))
        } catch (_: android.content.ActivityNotFoundException) {
            if (!download) {
                try {
                    ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://obsidian.md/download")))
                } catch (_: android.content.ActivityNotFoundException) {
                    OitApp.instance.core.toast(tr("无法打开 Obsidian 下载页面"), "warn")
                }
            } else OitApp.instance.core.toast(tr("无法打开 Obsidian 下载页面"), "warn")
        }
    }
    val musicStatus = when {
        installer.abi == null -> tr("不支持")
        installer.installed -> tr("已就绪")
        state == "downloading" -> tr("安装中…")
        state == "error" -> tr("安装失败")
        else -> tr("未安装")
    }
    SettingsCard {
        Text(tr("组件管理"), fontWeight = FontWeight.Bold, color = o.text)
        Target(target == "music") {
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(tr("音乐工具"), color = o.text, fontWeight = FontWeight.Medium)
                    Dim(musicStatus, size = 12, color = if (state == "error") o.warn else o.dim)
                }
                PlainButton(
                    if (expanded == "music") tr("收起")
                    else if (installer.installed) tr("管理") else tr("安装"),
                ) { expanded = if (expanded == "music") "" else "music" }
            }
        }
        if (expanded == "music") {
            Column(Modifier.fillMaxWidth().padding(top = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Dim(when {
                    installer.abi == null -> tr("此设备 ABI 暂不支持音乐运行时")
                    installer.installed -> tr("已安装 · {abi}", "abi" to installer.abi!!)
                    state == "downloading" -> tr("正在下载并校验…")
                    state == "error" -> tr("安装失败: {e}", "e" to tr(error))
                    else -> tr("尚未安装")
                }, size = 12, color = if (state == "error") o.warn else o.dim)
                if (state == "downloading") androidx.compose.material3.LinearProgressIndicator(Modifier.fillMaxWidth())
                if (installer.abi != null && !installer.installed) {
                    PlainButton(if (state == "error") tr("重试下载") else tr("下载资源包"), enabled = state != "downloading") {
                        installer.install()
                    }
                }
            }
        }
        HorizontalDivider(color = o.border.copy(alpha = 0.55f), modifier = Modifier.padding(vertical = 8.dp))
        Target(target == "obsidian") {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Obsidian", color = o.text, fontWeight = FontWeight.Medium)
                    Dim(tr("外部应用"), size = 12)
                }
                PlainButton(if (expanded == "obsidian") tr("收起") else tr("配置")) {
                    expanded = if (expanded == "obsidian") "" else "obsidian"
                }
            }
        }
        if (expanded == "obsidian") {
            Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                PlainButton(tr("打开 Obsidian")) { openObsidian(false) }
                PlainButton(tr("下载 Obsidian")) { openObsidian(true) }
            }
        }
    }
}

private fun savePage(tab: String, edits: MutableMap<String, String>) {
    val core = OitApp.instance.core
    val s = core.settings
    var staged = 0
    var instant = 0
    val errors = mutableListOf<String>()
    for (spec in Schema.ALL.filter { it.page == tab && it.delayed }) {
        val text = edits[spec.key] ?: continue
        val numeric = spec.kind == Kind.NUM || spec.kind == Kind.TIME
        val value: Any = if (numeric) s.fromUiNumber(spec.key, text) else text
        // 和排队中的值相同就不再重新排队 (不然等待时间会被重置)
        val cur = s.pending[spec.key]?.value ?: s.raw(spec.key)
        if (numeric && value is Double && cur is Double && kotlin.math.abs(value - cur) < 1e-9) continue
        if (!numeric && value.toString() == cur.toString()) continue
        val (r, msg) = core.stageSetting(spec.key, value)
        when (r) {
            StageResult.INSTANT -> instant++
            StageResult.STAGED -> staged++
            StageResult.INVALID -> errors.add(msg)
            else -> {}
        }
    }
    for (spec in Schema.ALL) if (spec.delayed && spec.page == tab) edits.remove(spec.key)
    when {
        errors.isNotEmpty() -> core.toast(errors.joinToString("\n"), "warn")
        staged + instant == 0 -> core.toast(tr("这一页没有修改."))
        else -> core.toast(tr("已保存: {i} 项立即生效, {s} 项 48 小时后生效.", "i" to instant, "s" to staged), "success")
    }
    core.changed()
}

/** 联网页里的"规则": 打开一个全屏弹窗 (原来的规则页). */
@Composable
private fun RulesCard() {
    val o = LocalOit.current
    var open by remember { mutableStateOf(false) }
    SettingsCard(Modifier.clickable { open = true }) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(tr("🛡  规则"), fontWeight = FontWeight.Bold, color = o.text, modifier = Modifier.weight(1f))
            PlainButton(tr("打开")) { open = true }
        }
    }
    if (open) androidx.compose.ui.window.Dialog(
        onDismissRequest = { open = false },
        properties = androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false),
    ) {
        androidx.compose.material3.Surface(Modifier.fillMaxSize(), color = o.bg) {
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(tr("🛡  规则"), fontWeight = FontWeight.Bold, color = o.text, fontSize = 18.sp, modifier = Modifier.weight(1f))
                    TextButton({ open = false }) { Text("✕", color = o.dim, fontSize = 18.sp) }
                }
                Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
                    RulesScreen { open = false; OitApp.instance.navRequests.tryEmit(it) }
                }
            }
        }
    }
}

@Composable
private fun WaitTag(key: String) {
    val o = LocalOit.current
    val tag = when (OitApp.instance.core.settings.waitTag(key)) {
        "instant" -> "⚡ " + tr("即时生效")
        "setup" -> tr("配置期内即时生效")
        "free" -> tr("这一次免等待")
        else -> ""
    }
    if (tag.isNotEmpty()) Text(tag, color = o.success, fontSize = 12.sp)
}

@Composable
private fun PendingLine(key: String) {
    val o = LocalOit.current
    val core = OitApp.instance.core
    val p = core.settings.pending[key] ?: return
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(tr("待生效: {v} · {at}", "v" to core.settings.display(key, p.value), "at" to core.settings.applyAtText(key)),
            color = o.warn, fontSize = 12.sp, modifier = Modifier.weight(1f))
        TextButton({ core.settings.cancel(key); core.changed() }) { Text(com.obliphur.oit.core.I18n.ic("✕"), color = o.danger) }
    }
}

@Composable
private fun OptionRow(spec: Spec, edits: MutableMap<String, String>) {
    val o = LocalOit.current
    val core = OitApp.instance.core
    val s = core.settings
    val ctx = LocalContext.current
    var askRestart by remember { mutableStateOf(false) }
    if (askRestart) Confirm(tr("界面主题"), tr("界面主题将在重启 OIT 后生效. 现在重启吗?"), false,
        { askRestart = false }) { (ctx as? MainActivity)?.restartUi() }
    SettingsCard {
        Text((if (s.raw(spec.key) != spec.default) "● " else "") + tr(spec.label), fontWeight = FontWeight.Bold, color = o.text)
        WaitTag(spec.key)
        PendingLine(spec.key)
        when (spec.kind) {
            Kind.CHOICE -> {
                val sel = edits[spec.key] ?: s.pending[spec.key]?.value?.toString() ?: s.str(spec.key)
                Segmented(spec.choices.map { it.first to tr(it.second) }, sel) { v ->
                    if (spec.key == "THEME") {
                        // 主题重启后才生效: 存下来, 弹窗问要不要现在重启
                        if (v != core.settings.str("THEME")) {
                            core.stageSetting(spec.key, v)
                            askRestart = true
                        }
                    } else if (!spec.delayed) {
                        val (_, msg) = core.stageSetting(spec.key, v)
                        core.toast(msg)
                    } else {
                        edits[spec.key] = v
                    }
                }
            }
            Kind.INSTANT_TEXT -> {
                val cur = s.str(spec.key)
                Segmented(spec.choices.map { it.first to tr(it.second) }, cur) {
                    core.stageSetting(spec.key, it); edits.remove(spec.key)
                }
                val custom = edits[spec.key] ?: cur
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(custom, { edits[spec.key] = it }, singleLine = true, shape = RoundedCornerShape(10.dp), modifier = Modifier.weight(1f))
                    TextButton({
                        if (custom.isNotBlank() && core.stageSetting(spec.key, custom.trim()).first != StageResult.INVALID)
                            edits.remove(spec.key)
                    }) { Text(tr("应用"), color = o.accent) }
                }
            }
            Kind.TEXT -> {
                val custom = edits[spec.key] ?: s.str(spec.key)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(custom, { edits[spec.key] = it }, singleLine = true, shape = RoundedCornerShape(10.dp), modifier = Modifier.weight(1f))
                    TextButton({
                        if (custom.isNotBlank() || spec.windows) {          // 提升时段可以清空
                            val (status, msg) = core.stageSetting(spec.key, custom.trim())
                            if (status != StageResult.INVALID) { edits.remove(spec.key); core.toast(msg) }
                        }
                    }) { Text(tr("应用修改"), color = o.accent) }
                }
            }
            Kind.CHIME -> ChimePicker(spec.key)
            Kind.NUM, Kind.TIME -> {}
        }
    }
}

@Composable
private fun ChimePicker(key: String) {
    val o = LocalOit.current
    val core = OitApp.instance.core
    val ctx = LocalContext.current
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            runCatching { ctx.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
            core.stageSetting(key, uri.toString())
        }
    }
    val value = core.settings.str(key).ifBlank { "__builtin__" }
    val choices = com.obliphur.oit.core.SoundEffects.choices
    val custom = choices.none { it.first == value }
    Segmented(choices.map { it.first to tr(it.second) }, value) { core.stageSetting(key, it) }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        PlainButton(tr("选择音频…")) { launcher.launch(arrayOf("audio/*")) }
        PlainButton(tr("▶ 试听")) {
            com.obliphur.oit.service.EffectPlayer.play(ctx, key, value) {}
        }
    }
    if (custom) {
        var label by remember(value) { mutableStateOf("") }
        LaunchedEffect(value) {
            label = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { audioName(ctx, value) }
        }
        Dim("🎵 " + label, size = 12, color = o.dim)
    }
}

/** 选好的音频文件的名字 (不含路径). */
private fun audioName(ctx: android.content.Context, uri: String): String {
    val u = Uri.parse(uri)
    runCatching {
        ctx.contentResolver.query(u, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0)?.takeIf { it.isNotBlank() }?.let { return it }
        }
    }
    return (u.lastPathSegment ?: "").substringAfterLast('/').substringAfterLast(':')
}

@Composable
private fun NumRow(spec: Spec, edits: MutableMap<String, String>, short: Boolean = false, note: String = "") {
    val o = LocalOit.current
    val s = OitApp.instance.core.settings
    val shown = edits[spec.key] ?: s.uiNumber(spec.key, s.pending[spec.key]?.value)
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 2.dp)) {
            Text((if (s.raw(spec.key) != spec.default) "● " else "") + tr(if (short) spec.short!! else spec.label), color = o.text, fontSize = 14.sp,
                modifier = Modifier.width(if (short) 56.dp else 148.dp).padding(end = 8.dp))
            OutlinedTextField(shown, { edits[spec.key] = it }, singleLine = true,
                shape = RoundedCornerShape(10.dp),
                keyboardOptions = KeyboardOptions(
                    keyboardType = if (spec.kind == Kind.TIME) KeyboardType.Text else KeyboardType.Decimal),
                suffix = { if (spec.unit.isNotEmpty()) Text(spec.unit, color = o.dim) },
                modifier = Modifier.weight(1f))
            if (note.isNotEmpty()) Text(note, color = o.dim, fontSize = 12.sp, modifier = Modifier.padding(start = 8.dp))
        }
        WaitTag(spec.key)
        if (s.pending.containsKey(spec.key)) PendingLine(spec.key)
    }
}

/** 下载进度: "3.2 / 18.2 MB · 120 KB/s", 重连过时加上次数. */
private fun updateProgress(u: com.obliphur.oit.service.Updater): String {
    fun mb(b: Long) = "%.1f".format(b / 1048576.0)
    var t = mb(u.got) + (if (u.total > 0) " / " + mb(u.total) else "") + " MB"
    if (u.speed > 0) t += " · ${u.speed / 1024} KB/s"
    if (u.retry > 0) t += " · " + tr("重连 {n} 次", "n" to u.retry)
    return t
}

/** 各页上 Android 特有的权限 / 系统设置入口. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PageExtras(tab: String, act: MainActivity, target: String?) {
    val o = LocalOit.current
    val ctx = LocalContext.current
    val app = OitApp.instance
    fun open(i: Intent) = runCatching { ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    if (tab == "basic") Target(target == "update") { SettingsCard {
        // 更新 (MECHANICS 16)
        LocalTick.current.value
        val u = app.updater
        Text(tr("⬆  更新"), fontWeight = FontWeight.Bold, color = o.text)
        val state = when (u.state) {
            "checking" -> tr("正在检查…")
            "latest" -> tr("已是最新版本")
            "dev" -> tr("开发版: 不会更新成发布版 (最新发布 {v})", "v" to u.latestText)
            "available" -> tr("发现新版本 {v}", "v" to u.latestText)
            "noapk" -> tr("发现新版本 {v}", "v" to u.latestText) + " · " + tr("这个发布里没有安卓安装包")
            "downloading" -> tr("正在下载更新…") + " " + updateProgress(u)
            "ready" -> tr("新版本 {v} 已下载", "v" to u.latestText)
            "error" -> tr("检查 / 更新失败: {e}", "e" to u.error)
            else -> ""
        }
        Dim(tr("当前版本 {v}", "v" to com.obliphur.oit.BuildConfig.VERSION_NAME) + if (state.isNotEmpty()) "  ·  $state" else "",
            size = 13, color = when (u.state) { "available", "ready" -> o.accent; "error", "noapk" -> o.warn; else -> o.dim })
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 2.dp)) {
            PlainButton(tr("检查更新"), enabled = u.state != "checking" && u.state != "downloading") { app.checkUpdate(auto = false) }
            if (u.canDownload) AccentButton(if (u.state == "error") tr("重新下载") else tr("立即更新")) { app.downloadUpdate() }
            if (u.state == "downloading") PlainButton(tr("取消下载")) { u.cancel() }
            if (u.state == "ready") AccentButton(tr("安装")) { u.install() }
            val peers = app.sync?.peers()?.isNotEmpty() == true
            // 这台手机连 GitHub 下载慢 / 下不动时: 请绑定的设备 (例如电脑) 下载好再从局域网发过来
            if (peers && (u.canDownload || u.state == "downloading")) PlainButton(tr("📥 让其他设备发来")) { app.askPeersForUpdate(true) }
            // 给绑定的其他设备下载安装包, 直接从局域网发过去 (对方不用自己去 GitHub 下载)
            if (peers) PlainButton(tr("📤 发给其他设备")) { app.relayUpdates(true) }
            PlainButton(tr("发布页")) { runCatching { u.openReleasePage() } }
        }
    } }
    if (tab !in listOf("basic", "net", "log", "window", "record")) return
    Target(target == tab) { when (tab) {
        "basic" -> SettingsCard {
            // 后台 / 熄屏时系统不暂停 OIT: 计时, 断网, 设备同步照常 (MECHANICS 15.3)
            val bg = com.obliphur.oit.service.Background
            val ignoring = bg.batteryIgnored(ctx)
            val restricted = bg.restricted(ctx)
            val data = bg.dataRestricted(ctx)
            Text(tr("后台运行"), fontWeight = FontWeight.Bold, color = o.text)
            Dim(if (ignoring) tr("不受电池优化限制") else tr("受电池优化限制"), size = 13,
                color = if (ignoring) o.success else o.warn)
            if (restricted) Dim(tr("电池设置为\"受限\": 在后台时 OIT 会被停下"), size = 13, color = o.warn)
            if (data) Dim(tr("限制了后台数据: 移动数据上在后台时不能同步"), size = 13, color = o.warn)
            bg.lastPauseAt?.let {
                Dim(tr("本次运行中被系统暂停过 {n} 次, 最近一次 {at} 起停了 {min} 分钟: 这段时间不能同步",
                    "n" to bg.pauses, "at" to it.format(com.obliphur.oit.core.Fmt.HM), "min" to (bg.lastPauseSec + 59) / 60),
                    size = 13, color = o.warn)
            }
            Dim(tr("在后台或熄屏时继续同步需要以上限制都解除. 部分手机 (vivo, 小米, 华为, OPPO 等) 不管这些, 照样在后台冻结 OIT: 还要在\"后台耗电\"里允许 OIT 后台高耗电 (或把电池设为\"无限制\"), 并允许自启动."),
                size = 12, color = o.dim)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (!ignoring) PlainButton(tr("解除电池优化")) { bg.requestBattery(ctx) }
                if (data) PlainButton(tr("允许后台数据")) { bg.dataSaver(ctx) }
                if (bg.hasPowerPage(ctx)) PlainButton(tr("后台耗电 (允许后台高耗电)")) { bg.openPower(ctx) }
                if (bg.hasAutostart(ctx)) PlainButton(tr("自启动")) { bg.openAutostart(ctx) }
                PlainButton(tr("应用信息 (电池)")) { bg.appDetails(ctx) }
            }
        }
        "net" -> SettingsCard {
            Text("VPN", fontWeight = FontWeight.Bold, color = o.text)
            val plan = OitVpnService.plan
            val running = OitVpnService.instance != null && plan != null
            val kind = when (plan) {
                is com.obliphur.oit.core.VpnPlan.BlockAll -> tr("全部断网")
                is com.obliphur.oit.core.VpnPlan.Dns -> if (plan.blockAll) tr("全屏蔽") else if (plan.filter) tr("按名单过滤 DNS") else tr("全部放行")
                else -> ""
            }
            Dim(when {
                app.vpnNeedsPermission -> tr("没有 VPN 权限")
                OitVpnService.leak -> tr("断网未生效")
                running -> tr("运行中") + " · " + kind + (if (OitVpnService.appBlock) " · " + tr("屏蔽合约禁止联网的应用") else "")
                else -> tr("未运行")
            }, size = 13, color = if (running && !OitVpnService.leak) o.success else o.warn)
            OitVpnService.lastError?.let { Dim(it, size = 11, color = o.dim) }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (app.vpnNeedsPermission) DangerButton(tr("授予 VPN 权限")) { act.requestVpn() }
                PlainButton(tr("系统 VPN 设置")) { open(Intent(SysSettings.ACTION_VPN_SETTINGS)) }
                if (running) PlainButton(tr("重新建立 VPN")) { OitVpnService.rebuild(ctx) }
            }
        }
        "log" -> if (Build.VERSION.SDK_INT >= 31) SettingsCard {
            val ok = ctx.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()
            Text(tr("准点提醒"), fontWeight = FontWeight.Bold, color = o.text)
            Dim(if (ok) tr("已允许精确闹钟") else tr("未允许精确闹钟"), size = 13, color = if (ok) o.success else o.warn)
            if (!ok) PlainButton(tr("允许精确闹钟")) {
                open(Intent(SysSettings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:${ctx.packageName}")))
            }
        }
        "window" -> SettingsCard {
            val ok = AppUsage.permitted(ctx)
            Text(tr("使用情况访问权限"), fontWeight = FontWeight.Bold, color = o.text)
            Dim(if (ok) tr("已授予") else tr("未授予"), size = 13, color = if (ok) o.success else o.warn)
            if (!ok) PlainButton(tr("去授予")) { open(Intent(SysSettings.ACTION_USAGE_ACCESS_SETTINGS)) }
        }
        "record" -> RecordingsCard(act)
    } }
}

// ════════════════ 录像 (目光 / 刻痕, MECHANICS 18.8) ════════════════

@Composable
private fun RecordingsCard(act: MainActivity) {
    LocalTick.current.value
    val dataVersion by OitApp.instance.version.collectAsState()
    val minute = LocalDateTime.now().let { it.hour * 60 + it.minute }
    val o = LocalOit.current
    val ctx = LocalContext.current
    val app = OitApp.instance
    val dataDir = java.io.File(ctx.filesDir, "data")

    var decrypting by remember { mutableStateOf(false) }

    fun play(f: java.io.File) {
        if (decrypting) return
        decrypting = true
        app.core.toast(tr("正在准备录像…"), "info")
        Thread {
            val res = runCatching { com.obliphur.oit.core.RecCrypto.decryptToCache(ctx.cacheDir, f) }
            app.main {
                decrypting = false
                res.onSuccess { mp4 ->
                    runCatching {
                        val uri = androidx.core.content.FileProvider.getUriForFile(ctx, "${ctx.packageName}.files", mp4)
                        ctx.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "video/mp4")
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
                    }.onFailure { app.core.toast(tr("打不开这个录像: {e}", "e" to (it.message ?: "?")), "warn") }
                }.onFailure { app.core.toast(tr("打不开这个录像: {e}", "e" to (it.message ?: "?")), "warn") }
            }
        }.apply { isDaemon = true }.start()
    }

    SettingsCard {
        Text(tr("🎬  录像"), fontWeight = FontWeight.Bold, color = o.text)
    }

    // 只展示最终 (合并 / 同步好) 的录像, 不展示片段 (MECHANICS 18.8)
    for ((kind, label) in listOf("camera" to tr("📷 摄像头 (目光)"), "screen" to tr("🖥 屏幕 (刻痕)"))) {
        val files = remember(kind, dataVersion, minute) { com.obliphur.oit.core.RecCrypto.listMerged(dataDir, kind) }
        val recording = app.recordManager.isRecording(kind)
        SettingsCard {
            val total = files.sumOf { it.size }
            Text(label + "   " + tr("{n} 个 · {size}", "n" to files.size, "size" to fmtSize(total)),
                fontWeight = FontWeight.Bold, color = o.text)
            Dim(tr("录像超过 3 天会自动清除."), size = 12)
            if (files.isEmpty())
                Dim(if (recording) tr("● 录制中, 结束后合并并同步.") else tr("还没有录像."),
                    size = 13, color = if (recording) o.danger else o.dim)
            for (rec in files.take(40)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 4.dp)) {
                    val when0 = rec.start?.format(com.obliphur.oit.core.Fmt.YMDHM) ?: rec.name
                    Column(modifier = Modifier.weight(1f)) {
                        Text(when0, color = o.text, fontSize = 13.sp)
                        Dim(fmtSize(rec.size), size = 11, color = o.dim)
                    }
                    PlainButton(tr("播放")) { play(rec.file) }
                    PlainButton(tr("删除")) {
                        app.recordManager.deleteRecording(com.obliphur.oit.core.RecCrypto.cidOf(rec.name), kind)
                    }
                }
            }
        }
    }
}

// ════════════════ Reset 页 (MECHANICS 9) ════════════════

@Composable
fun ResetScreen(onBack: (() -> Unit)? = null) {
    val dataVersion by OitApp.instance.version.collectAsState()
    val o = LocalOit.current
    val ctx = LocalContext.current
    var confirm by remember { mutableStateOf("") }
    var ask by remember { mutableStateOf("") }
    val ready = confirm.trim() == "RESET"
    val hasPeers = remember(dataVersion) { OitApp.instance.sync?.peers()?.isNotEmpty() == true }
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 22.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        if (onBack != null) PlainButton(tr("← 返回设置"), onClick = onBack)
        // 单焦危险操作卡: 警示 + 确认输入 + 主重置按钮集中在一处
        Column(
            Modifier
                .fillMaxWidth()
                .background(o.dangerBg, RoundedCornerShape(16.dp))
                .border(1.dp, o.danger.copy(alpha = 0.65f), RoundedCornerShape(16.dp))
                .padding(horizontal = 20.dp, vertical = 22.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(
                tr("⚠  警告:这会永久删除全部数据"),
                color = o.danger,
                fontWeight = FontWeight.Bold,
                fontSize = 15.sp,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                confirm,
                { confirm = it },
                singleLine = true,
                shape = RoundedCornerShape(10.dp),
                label = { Text(tr("输入 RESET 以确认")) },
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = o.danger,
                    unfocusedBorderColor = o.danger.copy(alpha = 0.4f),
                    focusedLabelColor = o.danger,
                    unfocusedLabelColor = o.dim,
                    focusedContainerColor = o.bg,
                    unfocusedContainerColor = o.bg,
                    cursorColor = o.danger,
                    focusedTextColor = o.text,
                    unfocusedTextColor = o.text,
                ),
                modifier = Modifier.fillMaxWidth(),
            )
            DangerButton(
                tr("🔄  重置并清除数据"),
                enabled = ready,
                modifier = Modifier.fillMaxWidth().height(46.dp),
            ) { ask = "reset" }
            HorizontalDivider(color = o.danger.copy(alpha = 0.2f), thickness = 1.dp)
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(tr("🗑  卸载"), color = o.text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                DangerButton(
                    tr("🗑  卸载 OIT"),
                    enabled = ready,
                    modifier = Modifier.fillMaxWidth().height(44.dp),
                ) { ask = "uninstall" }
            }
        }
        Flavor(tr("就这样回到一切之初,修正错误的抉择."))
    }
    when (ask) {
        "reset" -> Confirm(tr("重置确认"), tr("这将永久删除全部数据,不可撤销.") +
            if (hasPeers) "\n" + tr("绑定的设备也会清空数据 (绑定保留).") else "",
            true, { ask = "" }) {
            confirm = ""
            OitApp.instance.resetAll()
        }
        "uninstall" -> Confirm(tr("卸载"), tr("这将恢复网络并永久删除全部数据,然后打开系统的卸载确认.") +
            if (hasPeers) "\n" + tr("绑定的设备也会清空数据, 并解除和本机的绑定.") else "",
            true, { ask = "" }) {
            confirm = ""
            OitApp.instance.resetAll(uninstall = true)
            ctx.startActivity(Intent(Intent.ACTION_DELETE, Uri.parse("package:${ctx.packageName}")))
        }
    }
}
