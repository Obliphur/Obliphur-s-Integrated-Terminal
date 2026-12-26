package com.obliphur.oit.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.OitApp
import com.obliphur.oit.ai.Ai
import com.obliphur.oit.ai.Profile
import com.obliphur.oit.core.CompetencyEvidence
import com.obliphur.oit.core.CompetencyFramework
import com.obliphur.oit.core.CourseCatalog
import com.obliphur.oit.core.CourseDefinition
import com.obliphur.oit.core.CourseMastery
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.LearningReport
import com.obliphur.oit.core.objects
import com.obliphur.oit.core.strings
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

private val RadarTargetGold = Color(0xFFB8891F)
private val RadarBaselineGrey = Color(0xFF829384)
private val SoftGreenBg = Color(0xFFE3EADC)

/** 从学习报告跳转到统一训练/检验页的参数。 */
internal data class ReportLaunchConfig(
    val courseId: String,
    val scope: String = "subject",
    val scopeIds: List<String> = emptyList(),
    val abilityIds: List<String> = emptyList(),
    val mode: String = "smart",
    val difficultyRange: Pair<Int, Int> = 20 to 80,
    val noveltyRange: Pair<Int, Int> = 20 to 80,
    val budgetQuestions: Int = 0,
    val budgetMinutes: Int = 0,
    val reason: String = "",
    val launchId: String = "",
)

private fun romanLevel(raw: String?): String = when (raw?.trim()?.uppercase()) {
    "I" -> "Ⅰ"
    "II" -> "Ⅱ"
    "III" -> "Ⅲ"
    "IV" -> "Ⅳ"
    "V" -> "Ⅴ"
    else -> "待测"
}

private fun formatDurationMs(ms: Long): String {
    if (ms <= 0L) return "0 分钟"
    val totalSec = ms / 1000L
    if (totalSec < 60L) return "${totalSec} 秒"
    val totalMin = totalSec / 60L
    val h = totalMin / 60L
    val m = totalMin % 60L
    return when {
        h > 0 && m > 0 -> "${h} 时 ${m} 分"
        h > 0 -> "${h} 小时"
        else -> "${m} 分钟"
    }
}

private fun formatRatePct(rate: Double?): String =
    if (rate == null) "—" else "${((rate * 1000.0).roundToInt() / 10.0)}%"

private fun reportTypeLabel(type: String): String = when (type) {
    "session" -> "本次训练"
    "daily" -> "日报"
    "weekly" -> "周报"
    "monthly" -> "月报"
    "custom" -> "自定义"
    else -> type.ifBlank { "自定义" }
}

private fun presetToReportType(preset: String): String = when (preset) {
    "session" -> "session"
    "today" -> "daily"
    "7d" -> "weekly"
    "30d" -> "monthly"
    else -> "custom"
}

private fun modeLabel(mode: String): String = when (mode) {
    "smart" -> "智能混合"
    "practice" -> "辅助练习"
    "independent" -> "独立检验"
    "test" -> "独立检验"
    "variant" -> "错因变式"
    "review" -> "延迟复验"
    else -> mode
}

private fun scopeLabel(scope: String): String = when (scope) {
    "chapter" -> "单章"
    "chapters" -> "多章"
    "subject" -> "全科"
    "ability" -> "子能力"
    "diagnosis" -> "全面诊断"
    else -> scope
}

private fun bucketOf(value: Int): String = when {
    value < 30 -> "0-29"
    value < 50 -> "30-49"
    value < 70 -> "50-69"
    value < 90 -> "70-89"
    else -> "90-100"
}

private fun courseNameOf(courseId: String, courses: List<CourseDefinition>): String =
    if (courseId == "all" || courseId.isBlank()) "全部学科"
    else courses.firstOrNull { it.id == courseId }?.name ?: CourseCatalog.course(courseId)?.name ?: courseId

private fun pickAiProfile(store: CourseProgressStore, role: String): Profile {
    val config = OitApp.instance.core.comm.aiConfig()
    val preferred = store.teacherSettings().optString(role)
    return if (preferred.isNotBlank() && config.configs().any { it.id == preferred }) {
        config.profile(preferred)
    } else {
        config.profile()
    }
}

private fun frameworkFor(comp: JSONObject, courseId: String): JSONObject? =
    comp.optJSONObject("frameworks")?.optJSONObject(courseId)

/** 收集课程章节标题与已存微课标题，用于校验素养体系不得照搬大纲。 */
internal fun collectForbiddenTitles(store: CourseProgressStore, courseId: String): Set<String> {
    val titles = linkedSetOf<String>()
    val chapters = CourseCatalog.curriculum(courseId)?.topics.orEmpty()
    for (topic in chapters) {
        if (topic.title.isNotBlank()) titles.add(topic.title.trim())
        if (store.isGaokao(courseId)) {
            runCatching { store.gaokaoTrack(courseId, topic) }.getOrNull()?.lessons?.forEach { ls ->
                if (ls.title.isNotBlank()) titles.add(ls.title.trim())
            }
        }
    }
    return titles
}

private fun abilityNameMap(fw: JSONObject?): Map<String, String> {
    if (fw == null) return emptyMap()
    val out = mutableMapOf<String, String>()
    fw.optJSONArray("dimensions")?.objects().orEmpty().forEach { dim ->
        dim.optJSONArray("sub_abilities")?.objects().orEmpty().forEach { ab ->
            val id = ab.optString("id")
            if (id.isNotBlank()) out[id] = ab.optString("name").ifBlank { id }
        }
    }
    return out
}

private fun jsonObjToLaunchConfig(rec: JSONObject, fallbackCourseId: String): ReportLaunchConfig {
    val diffArr = rec.optJSONArray("difficulty_range")
    val dLow = diffArr?.optInt(0, 20) ?: 20
    val dHigh = diffArr?.optInt(1, 80) ?: 80
    val novArr = rec.optJSONArray("novelty_range")
    val nLow = novArr?.optInt(0, 20) ?: 20
    val nHigh = novArr?.optInt(1, 80) ?: 80
    return ReportLaunchConfig(
        courseId = rec.optString("course_id").takeIf { it.isNotBlank() && it != "all" } ?: fallbackCourseId,
        scope = rec.optString("scope").ifBlank { "subject" },
        scopeIds = rec.optJSONArray("scope_ids")?.strings().orEmpty(),
        abilityIds = rec.optJSONArray("ability_ids")?.strings().orEmpty(),
        mode = rec.optString("mode").ifBlank { "smart" },
        difficultyRange = dLow.coerceIn(0, 100) to dHigh.coerceIn(dLow.coerceIn(0, 100), 100),
        noveltyRange = nLow.coerceIn(0, 100) to nHigh.coerceIn(nLow.coerceIn(0, 100), 100),
        reason = rec.optString("reason"),
    )
}

private data class DrillFilter(
    val title: String,
    val cause: String = "",
    val day: String = "",
    val courseId: String = "",
    val difficultyBucket: String = "",
    val noveltyBucket: String = "",
)

/** 学习报告主页面：包含共享筛选栏与四个子页签（学习概况 / 素养画像 / 教师评语 / 历史报告）。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CourseReportScreen(
    store: CourseProgressStore,
    enabledCourses: List<CourseDefinition>,
    refresh: Int,
    onRefresh: () -> Unit,
    onLaunchTraining: (ReportLaunchConfig) -> Unit,
) {
    val o = LocalOit.current
    var localRev by remember { mutableIntStateOf(0) }
    val comp = remember(store, refresh, localRev) { store.competency() }

    var selectedCourseId by rememberSaveable { mutableStateOf("all") }
    var preset by rememberSaveable { mutableStateOf("7d") }
    var customStart by rememberSaveable { mutableStateOf(LocalDate.now().minusDays(6).toString()) }
    var customEnd by rememberSaveable { mutableStateOf(LocalDate.now().toString()) }
    var selectedSessionId by rememberSaveable { mutableStateOf("") }
    var subTab by rememberSaveable { mutableStateOf("overview") }

    // 确保已选学科仍然可用
    val validCourseIds = remember(enabledCourses, comp) {
        val ids = linkedSetOf("all")
        enabledCourses.forEach { ids.add(it.id) }
        comp.optJSONObject("frameworks")?.keys()?.forEach { ids.add(it) }
        ids
    }
    if (selectedCourseId !in validCourseIds) selectedCourseId = "all"

    // 最近训练会话列表
    val sessionsList = remember(comp, selectedCourseId) {
        val sesMap = comp.optJSONObject("sessions") ?: JSONObject()
        val list = mutableListOf<JSONObject>()
        sesMap.keys().forEach { k ->
            val ses = sesMap.optJSONObject(k) ?: return@forEach
            if (selectedCourseId != "all" && ses.optString("course_id") != selectedCourseId) return@forEach
            list.add(ses)
        }
        list.sortByDescending { maxOf(it.optLong("started_at", 0L), it.optLong("updated_at", 0L)) }
        list
    }
    if (preset == "session" && selectedSessionId.isNotBlank() && sessionsList.none { it.optString("id") == selectedSessionId }) {
        selectedSessionId = sessionsList.firstOrNull()?.optString("id").orEmpty()
    }
    if (preset == "session" && selectedSessionId.isBlank()) {
        selectedSessionId = sessionsList.firstOrNull()?.optString("id").orEmpty()
    }

    val activeSession = remember(sessionsList, selectedSessionId) {
        sessionsList.firstOrNull { it.optString("id") == selectedSessionId }
    }
    val sessionDay = remember(activeSession) {
        val ts = activeSession?.optLong("started_at", 0L) ?: 0L
        if (ts > 0L) CompetencyEvidence.localDayFromMs(ts) else LocalDate.now().toString()
    }
    val period = remember(preset, customStart, customEnd, sessionDay) {
        when (preset) {
            "custom" -> LearningReport.resolvePeriod("custom", customStart, customEnd)
            "session" -> LearningReport.resolvePeriod("session", sessionDay, sessionDay)
            else -> LearningReport.resolvePeriod(preset)
        }
    }
    val startDay = period.getValue("start_day")
    val endDay = period.getValue("end_day")

    var drillFilter by remember { mutableStateOf<DrillFilter?>(null) }
    var regradingEvidence by remember { mutableStateOf<JSONObject?>(null) }

    // 共享顶部筛选栏
    OitCard {
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            FilterPill("全部学科", selectedCourseId == "all") { selectedCourseId = "all" }
            enabledCourses.forEach { c ->
                FilterPill(c.name, selectedCourseId == c.id) { selectedCourseId = c.id }
            }
        }
        Spacer(Modifier.height(8.dp))
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            listOf(
                "session" to "本次训练",
                "today" to "今日",
                "7d" to "最近 7 天",
                "30d" to "最近 30 天",
                "custom" to "自定义",
            ).forEach { (id, label) ->
                FilterPill(label, preset == id) { preset = id }
            }
        }
        if (preset == "custom") {
            Spacer(Modifier.height(8.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = customStart,
                    onValueChange = { customStart = it.take(10) },
                    label = { Text("开始日期") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
                OutlinedTextField(
                    value = customEnd,
                    onValueChange = { customEnd = it.take(10) },
                    label = { Text("结束日期") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
            }
        } else if (preset == "session") {
            Spacer(Modifier.height(8.dp))
            if (sessionsList.isEmpty()) {
                Dim("暂无训练会话", size = 13)
            } else {
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    sessionsList.take(12).forEach { ses ->
                        val sid = ses.optString("id")
                        val ts = ses.optLong("started_at", 0L)
                        val dayStr = if (ts > 0L) CompetencyEvidence.localDayFromMs(ts) else ""
                        val cname = courseNameOf(ses.optString("course_id"), enabledCourses)
                        val qCount = ses.optJSONArray("question_ids")?.length() ?: 0
                        FilterPill("$dayStr · $cname · ${qCount}题", sid == selectedSessionId) {
                            selectedSessionId = sid
                        }
                    }
                }
            }
        }
    }

    // 4 个子页签
    Segmented(
        listOf(
            "overview" to "学习概况",
            "profile" to "素养画像",
            "commentary" to "教师评语",
            "history" to "历史报告",
        ),
        subTab,
    ) { subTab = it }

    when (subTab) {
        "overview" -> ReportOverviewTab(
            comp = comp,
            courses = enabledCourses,
            courseId = selectedCourseId,
            preset = preset,
            startDay = startDay,
            endDay = endDay,
            sessionId = if (preset == "session") selectedSessionId else "",
            adaptiveEnabled = store.adaptiveTeachingEnabled(),
            onOpenDrill = { drillFilter = it },
        )
        "profile" -> ReportProfileTab(
            store = store,
            comp = comp,
            courses = enabledCourses,
            courseId = selectedCourseId,
            startDay = startDay,
            endDay = endDay,
            onSelectCourse = { selectedCourseId = it },
            onMutated = {
                localRev++
                onRefresh()
            },
            onLaunchTraining = onLaunchTraining,
        )
        "commentary" -> ReportCommentaryTab(
            store = store,
            comp = comp,
            courses = enabledCourses,
            courseId = selectedCourseId,
            initialPreset = preset,
            startDay = startDay,
            endDay = endDay,
            sessionId = if (preset == "session") selectedSessionId else "",
            onMutated = {
                localRev++
                onRefresh()
            },
            onLaunchTraining = onLaunchTraining,
        )
        else -> ReportHistoryTab(
            comp = comp,
            courses = enabledCourses,
            initialCourseId = selectedCourseId,
        )
    }

    // 证据下钻弹窗
    val activeDrill = drillFilter
    if (activeDrill != null) {
        DrillDownDialog(
            comp = comp,
            courses = enabledCourses,
            courseId = selectedCourseId,
            preset = preset,
            startDay = startDay,
            endDay = endDay,
            sessionId = if (preset == "session") selectedSessionId else "",
            filter = activeDrill,
            onDismiss = { drillFilter = null },
            onRegrade = { ev -> regradingEvidence = ev },
        )
    }

    // 重判弹窗
    val targetEv = regradingEvidence
    if (targetEv != null) {
        RegradeDialog(
            evidence = targetEv,
            store = store,
            onDismiss = { regradingEvidence = null },
            onSaved = {
                regradingEvidence = null
                localRev++
                onRefresh()
            },
        )
    }
}

@Composable
private fun FilterPill(label: String, selected: Boolean, onClick: () -> Unit) {
    val o = LocalOit.current
    val shape = RoundedCornerShape(18.dp)
    Box(
        modifier = Modifier
            .clip(shape)
            .background(if (selected) o.accent else o.card)
            .border(1.dp, if (selected) o.accent else o.border, shape)
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 6.dp),
    ) {
        Text(
            text = label,
            color = if (selected) o.onAccent else o.text,
            fontSize = 13.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            maxLines = 1,
        )
    }
}

@Composable
private fun MetricCard(
    title: String,
    value: String,
    accent: Color? = null,
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
) {
    val o = LocalOit.current
    OitCard(modifier = if (onClick != null) modifier.clickable(onClick = onClick) else modifier) {
        Dim(title, size = 12)
        Spacer(Modifier.height(4.dp))
        Text(
            text = value,
            style = TextStyle(fontFeatureSettings = "tnum"),
            color = accent ?: o.text,
            fontSize = 19.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun DistributionRow(label: String, count: Int, maxCount: Int, barColor: Color, onClick: () -> Unit) {
    val o = LocalOit.current
    val ratio = if (maxCount <= 0) 0f else (count.toFloat() / maxCount).coerceIn(0f, 1f)
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, Modifier.width(64.dp), color = o.text, fontSize = 13.sp, maxLines = 1)
        Box(
            Modifier
                .weight(1f)
                .height(10.dp)
                .clip(RoundedCornerShape(5.dp))
                .background(o.border.copy(alpha = 0.45f)),
        ) {
            if (ratio > 0f) {
                Box(
                    Modifier
                        .fillMaxWidth(ratio)
                        .height(10.dp)
                        .clip(RoundedCornerShape(5.dp))
                        .background(barColor),
                )
            }
        }
        Spacer(Modifier.width(8.dp))
        Text(count.toString(), Modifier.width(28.dp), color = o.dim, fontSize = 12.sp)
    }
}

private fun ppText(delta: Double): String =
    (if (delta > 0) "+" else "") + ((delta * 10.0).roundToInt() / 10.0) + " pp"

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReportOverviewTab(
    comp: JSONObject,
    courses: List<CourseDefinition>,
    courseId: String,
    preset: String,
    startDay: String,
    endDay: String,
    sessionId: String,
    adaptiveEnabled: Boolean,
    onOpenDrill: (DrillFilter) -> Unit,
) {
    val o = LocalOit.current
    val overview = remember(comp, courseId, preset, startDay, endDay, sessionId, adaptiveEnabled) {
        LearningReport.computeOverview(comp, courseId, preset, startDay, endDay, sessionId, adaptiveEnabled = adaptiveEnabled)
    }
    val completed = overview.optInt("completed_questions", 0)
    val durationMissing = overview.optBoolean("duration_missing", false)
    val activeMs = overview.optLong("active_duration_ms", 0L)
    val indRateLabel = overview.optString("independent_part_rate_label", "暂无独立检验")
    val hintRate = if (overview.isNull("hint_usage_rate")) null else overview.optDouble("hint_usage_rate")
    val revTotal = overview.optInt("review_part_total", 0)
    val revPassed = overview.optInt("review_part_passed", 0)
    val revRate = if (overview.isNull("review_part_rate")) null else overview.optDouble("review_part_rate")
    val indQ = overview.optInt("independent_questions", 0)
    val astQ = overview.optInt("assisted_questions", 0)
    val comparison = overview.optJSONObject("comparison") ?: JSONObject()
    val shifted = comparison.optBoolean("composition_shifted", false)
    val neutralNotice = comparison.optString("neutral_notice")
    val indDelta = if (comparison.isNull("independent_rate_delta_pp")) null else comparison.optDouble("independent_rate_delta_pp")
    val revDelta = if (comparison.isNull("review_rate_delta_pp")) null else comparison.optDouble("review_rate_delta_pp")

    // 4 张核心概览卡片（2x2）
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        MetricCard(
            title = "有效训练时长",
            value = if (durationMissing) "记录缺失" else formatDurationMs(activeMs),
            accent = if (durationMissing) o.warn else o.strong,
            modifier = Modifier.weight(1f),
        )
        MetricCard(
            title = "完成题数",
            value = completed.toString(),
            accent = o.strong,
            modifier = Modifier.weight(1f),
            onClick = { onOpenDrill(DrillFilter("全部作答明细")) },
        )
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        MetricCard(
            title = "独立分项通过率",
            value = indRateLabel,
            accent = if (overview.isNull("independent_part_rate")) o.dim else o.accent,
            modifier = Modifier.weight(1f),
            onClick = { onOpenDrill(DrillFilter("独立检验明细")) },
        )
        MetricCard(
            title = "提示使用率",
            value = formatRatePct(hintRate),
            accent = o.text,
            modifier = Modifier.weight(1f),
        )
    }

    // 次级指标行
    OitCard {
        FlowRow(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Column {
                Dim("延迟复验通过率", size = 12)
                Text(
                    if (revTotal == 0) "暂无" else "${formatRatePct(revRate)} ($revPassed/$revTotal)",
                    color = o.text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp,
                )
            }
            Column {
                Dim("独立题 / 辅助题", size = 12)
                Text("$indQ / $astQ", color = o.text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
            }
            if (!shifted && indDelta != null) {
                Column {
                    Dim("独立通过率环比", size = 12)
                    Text(
                        ppText(indDelta),
                        color = if (indDelta >= 0) o.success else o.danger,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 14.sp,
                    )
                }
            }
            if (!shifted && revDelta != null) {
                Column {
                    Dim("复验环比", size = 12)
                    Text(
                        ppText(revDelta),
                        color = if (revDelta >= 0) o.success else o.danger,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 14.sp,
                    )
                }
            }
        }
        if (shifted && neutralNotice.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            Surface(color = Color(0xFFF6EFE0), shape = RoundedCornerShape(6.dp)) {
                Text(
                    neutralNotice,
                    color = o.warn,
                    fontSize = 12.sp,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 6.dp),
                )
            }
        }
    }

    // 按学科时长
    val bySubject = overview.optJSONObject("by_subject_duration") ?: JSONObject()
    val subjKeys = bySubject.keys().asSequence().toList()
    if (subjKeys.isNotEmpty()) {
        val maxDur = subjKeys.maxOfOrNull { bySubject.optLong(it, 0L) } ?: 0L
        OitCard {
            Heading("各学科时长")
            subjKeys.forEach { cid ->
                val ms = bySubject.optLong(cid, 0L)
                val name = courseNameOf(cid, courses)
                val ratio = if (maxDur <= 0L) 0f else (ms.toFloat() / maxDur).coerceIn(0f, 1f)
                Row(
                    Modifier
                        .fillMaxWidth()
                        .clickable { onOpenDrill(DrillFilter("$name · 作答明细", courseId = cid)) }
                        .padding(vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(name, Modifier.width(84.dp), color = o.text, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Box(Modifier.weight(1f).height(10.dp).clip(RoundedCornerShape(5.dp)).background(o.border.copy(alpha = 0.45f))) {
                        Box(Modifier.fillMaxWidth(ratio).height(10.dp).clip(RoundedCornerShape(5.dp)).background(o.accent))
                    }
                    Spacer(Modifier.width(8.dp))
                    Text(formatDurationMs(ms), color = o.dim, fontSize = 12.sp)
                }
            }
        }
    }

    // 每日题量柱状图
    val daily = overview.optJSONArray("daily_volume")?.objects().orEmpty()
    if (daily.isNotEmpty()) {
        val maxQ = daily.maxOfOrNull { it.optInt("completed_questions", 0) } ?: 0
        OitCard {
            Heading("每日完成题量")
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(top = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.Bottom,
            ) {
                daily.forEach { row ->
                    val d = row.optString("day")
                    val q = row.optInt("completed_questions", 0)
                    val hFrac = if (maxQ <= 0) 0f else (q.toFloat() / maxQ).coerceIn(0f, 1f)
                    val shortDay = if (d.length >= 10) d.substring(5) else d
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        modifier = Modifier
                            .width(34.dp)
                            .clickable { onOpenDrill(DrillFilter("$d · 作答明细", day = d)) },
                    ) {
                        Text(if (q > 0) q.toString() else "", color = o.dim, fontSize = 10.sp)
                        Box(Modifier.height(72.dp), contentAlignment = Alignment.BottomCenter) {
                            Box(
                                Modifier
                                    .width(18.dp)
                                    .height(if (q == 0) 3.dp else (8f + 60f * hFrac).dp)
                                    .clip(RoundedCornerShape(topStart = 4.dp, topEnd = 4.dp))
                                    .background(if (q == 0) o.border else o.accent),
                            )
                        }
                        Text(shortDay, color = o.dim, fontSize = 10.sp, maxLines = 1)
                    }
                }
            }
        }
    }

    // 难度 / 新颖度分布
    val diffDist = overview.optJSONObject("difficulty_distribution") ?: JSONObject()
    val novDist = overview.optJSONObject("novelty_distribution") ?: JSONObject()
    val buckets = listOf("0-29", "30-49", "50-69", "70-89", "90-100")
    val diffMax = buckets.maxOfOrNull { diffDist.optInt(it, 0) } ?: 0
    val novMax = buckets.maxOfOrNull { novDist.optInt(it, 0) } ?: 0
    OitCard {
        Heading("难度分布")
        buckets.forEach { b ->
            DistributionRow(b, diffDist.optInt(b, 0), maxOf(1, diffMax), o.accent) {
                onOpenDrill(DrillFilter("难度 $b · 作答明细", difficultyBucket = b))
            }
        }
        Spacer(Modifier.height(10.dp))
        Heading("新颖度分布")
        buckets.forEach { b ->
            DistributionRow(b, novDist.optInt(b, 0), maxOf(1, novMax), RadarTargetGold) {
                onOpenDrill(DrillFilter("新颖度 $b · 作答明细", noveltyBucket = b))
            }
        }
    }

    // 常见错因
    val causes = overview.optJSONArray("common_causes")?.objects().orEmpty()
    OitCard {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Heading("常见错因", Modifier.weight(1f))
            PlainButton("查看明细") { onOpenDrill(DrillFilter("全部作答明细")) }
        }
        if (causes.isEmpty()) {
            Dim("当前区间暂无错因记录", size = 13)
        } else {
            val maxC = causes.maxOfOrNull { it.optInt("count", 0) } ?: 1
            causes.forEach { row ->
                val c = row.optString("cause")
                val n = row.optInt("count", 0)
                DistributionRow(c, n, maxC, o.danger) {
                    onOpenDrill(DrillFilter("错因「$c」· 作答明细", cause = c))
                }
            }
        }
    }

    // 默认折叠的「教学效果」区域（最小化展示）
    val effect = overview.optJSONObject("analytics")?.optJSONObject("teaching_effect")
    if (effect != null) {
        var effectExpanded by rememberSaveable(courseId) { mutableStateOf(false) }
        var diagExpanded by rememberSaveable(courseId) { mutableStateOf(false) }
        val headline = effect.optString("headline")
        OitCard {
            Row(
                Modifier.fillMaxWidth().clickable { effectExpanded = !effectExpanded }.padding(vertical = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Heading("教学效果")
                    if (headline.isNotBlank()) Dim(headline, size = 12)
                }
                Dim(if (effectExpanded) "收起" else "展开", size = 12)
            }
            if (effectExpanded) {
                Spacer(Modifier.height(8.dp))
                Dim("当前采用：${effect.optString("current_label", "默认策略")}", size = 13)
                val rows = effect.optJSONArray("rows")?.objects().orEmpty()
                if (rows.isEmpty()) {
                    Spacer(Modifier.height(4.dp))
                    Dim("暂未积累足够的可归因教学记录。", size = 12)
                } else {
                    Spacer(Modifier.height(6.dp))
                    rows.forEach { r ->
                        val rateTxt = if (r.isNull("independent_pass_rate")) "—" else formatRatePct(r.optDouble("independent_pass_rate"))
                        Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(r.optString("label"), Modifier.weight(1.4f), color = o.text, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Dim("${r.optInt("samples")}题", Modifier.width(46.dp), size = 12)
                            Dim(rateTxt, Modifier.width(56.dp), size = 12)
                            Dim(r.optString("score_display", "样本不足"), Modifier.width(56.dp), size = 12)
                        }
                    }
                }
                effect.optJSONObject("last_adjustment")?.let { adj ->
                    Spacer(Modifier.height(6.dp))
                    Dim("最近调整：${adj.optString("reason")}", size = 12)
                }
                val ktRows = effect.optJSONArray("by_knowledge_type")?.objects().orEmpty()
                if (ktRows.isNotEmpty()) {
                    Spacer(Modifier.height(4.dp))
                    Dim("分类型偏好：${ktRows.joinToString("；") { "${it.optString("knowledge_type")} → ${it.optString("preferred_label")}" }}", size = 12)
                }
                val unv = effect.optJSONArray("unverified_candidates")?.objects().orEmpty()
                if (unv.isNotEmpty()) {
                    Spacer(Modifier.height(4.dp))
                    Dim("待验证候选：${unv.joinToString("、") { it.optString("label") }}", size = 12)
                }
                if (com.obliphur.oit.BuildConfig.DEV_BUILD) {
                    Spacer(Modifier.height(8.dp))
                    PlainButton(if (diagExpanded) "收起开发者诊断" else "开发者诊断") { diagExpanded = !diagExpanded }
                    if (diagExpanded) {
                        val diag = effect.optJSONObject("diagnostics") ?: JSONObject()
                        Dim(
                            "adaptive=${effect.optBoolean("adaptive_enabled")} level=${effect.optString("level")} " +
                                "actionable=${effect.optBoolean("actionable")} bucket=${diag.optString("bucket_level")} " +
                                "episodes=${diag.optInt("total_episodes")} samples=${diag.optInt("comparable_samples")} " +
                                "l1=${diag.optInt("qualified_l1")} l3=${diag.optInt("qualified_l3")} " +
                                "explore=${diag.optDouble("explore_prob")} obs=${diag.optInt("obs_since_switch")}",
                            size = 11,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun RadarChartCanvas(
    labels: List<String>,
    endValues: List<Double?>,
    startValues: List<Double?>,
    targetValues: List<Double?>,
    showBaseline: Boolean,
    showTarget: Boolean,
    accentColor: Color,
    labelColor: Color,
    gridColor: Color,
    modifier: Modifier = Modifier,
) {
    val measurer = rememberTextMeasurer()
    Canvas(modifier = modifier) {
        val n = labels.size
        if (n < 3) return@Canvas
        val cx = size.width / 2f
        val cy = size.height / 2f
        val radius = minOf(size.width, size.height) * 0.31f
        val startAngle = -PI / 2.0

        fun pointAt(axis: Int, value: Double, limit: Double = 5.0): Offset {
            val angle = startAngle + 2.0 * PI * axis / n
            val r = (value.coerceIn(0.0, limit) / 5.0).toFloat() * radius
            return Offset(cx + (cos(angle) * r).toFloat(), cy + (sin(angle) * r).toFloat())
        }

        // 同心等级环（I–V）
        for (lv in 1..5) {
            val ring = Path()
            for (i in 0 until n) {
                val p = pointAt(i, lv.toDouble())
                if (i == 0) ring.moveTo(p.x, p.y) else ring.lineTo(p.x, p.y)
            }
            ring.close()
            drawPath(ring, color = gridColor.copy(alpha = 0.65f), style = Stroke(width = 1.5f))
        }

        // 轴线与维度标签
        for (i in 0 until n) {
            val outer = pointAt(i, 5.0)
            drawLine(gridColor, Offset(cx, cy), outer, strokeWidth = 1.5f)
            val labelPos = pointAt(i, 6.15, 6.15)
            val textResult = measurer.measure(
                text = labels[i],
                style = TextStyle(color = labelColor, fontSize = 12.sp, fontWeight = FontWeight.Medium,
                    textAlign = androidx.compose.ui.text.style.TextAlign.Center),
                constraints = androidx.compose.ui.unit.Constraints(maxWidth = (size.width * .28f).toInt().coerceAtLeast(1)),
                maxLines = 3, overflow = TextOverflow.Ellipsis,
            )
            drawText(
                textLayoutResult = textResult,
                topLeft = Offset(
                    (labelPos.x - textResult.size.width / 2f).coerceIn(2f, (size.width - textResult.size.width - 2f).coerceAtLeast(2f)),
                    (labelPos.y - textResult.size.height / 2f).coerceIn(2f, (size.height - textResult.size.height - 2f).coerceAtLeast(2f)),
                ),
            )
        }

        fun drawSeries(values: List<Double?>, color: Color, strokeWidth: Float, dashed: Boolean, dotRadius: Float) {
            val effect = if (dashed) PathEffect.dashPathEffect(floatArrayOf(12f, 8f), 0f) else null
            // 仅连接相邻且均为非空的维度，待测项留空，绝不连到原点
            for (i in 0 until n) {
                val j = (i + 1) % n
                val a = values.getOrNull(i)
                val b = values.getOrNull(j)
                if (a != null && b != null) {
                    drawLine(
                        color = color,
                        start = pointAt(i, a),
                        end = pointAt(j, b),
                        strokeWidth = strokeWidth,
                        pathEffect = effect,
                    )
                }
            }
            for (i in 0 until n) {
                val v = values.getOrNull(i) ?: continue
                drawCircle(color = color, radius = dotRadius, center = pointAt(i, v))
            }
        }

        // 缺测维度保留断点，只有完整数据才填充轮廓。
        if (endValues.size == n && endValues.all { it != null && it.isFinite() }) {
            val area = Path()
            endValues.forEachIndexed { index, value ->
                val p = pointAt(index, requireNotNull(value))
                if (index == 0) area.moveTo(p.x, p.y) else area.lineTo(p.x, p.y)
            }
            area.close()
            drawPath(area, color = accentColor.copy(alpha = .16f))
        }
        if (showTarget) drawSeries(targetValues, RadarTargetGold, 4f, dashed = true, dotRadius = 5f)
        if (showBaseline) drawSeries(startValues, RadarBaselineGrey, 4f, dashed = true, dotRadius = 5f)
        drawSeries(endValues, accentColor, 5f, dashed = false, dotRadius = 7f)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReportProfileTab(
    store: CourseProgressStore,
    comp: JSONObject,
    courses: List<CourseDefinition>,
    courseId: String,
    startDay: String,
    endDay: String,
    onSelectCourse: (String) -> Unit,
    onMutated: () -> Unit,
    onLaunchTraining: (ReportLaunchConfig) -> Unit,
) {
    val o = LocalOit.current
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf("") }
    var statusError by remember { mutableStateOf(false) }
    var statusCourse by remember { mutableStateOf("") }
    var generating by remember { mutableStateOf(false) }
    var showDiagnosisDialog by remember { mutableStateOf(false) }

    if (courseId == "all") {
        val summary = remember(comp, startDay, endDay) {
            CompetencyEvidence.computeProfile(comp, "all", startDay, endDay)
        }
        val subjectRows = remember(summary, courses) {
            val existing = summary.optJSONArray("subjects")?.objects().orEmpty().associateBy { it.optString("course_id") }
            val allIds = (courses.map { it.id } + existing.keys).distinct()
            allIds.map { cid -> cid to (existing[cid] ?: CompetencyEvidence.computeProfile(comp, cid, startDay, endDay)) }
        }
        subjectRows.forEach { (cid, row) ->
            val detail = remember(comp, cid, startDay, endDay) {
                CompetencyEvidence.computeProfile(comp, cid, startDay, endDay)
            }
            val cname = courseNameOf(cid, courses)
            val dims = detail.optJSONArray("dimensions")?.objects().orEmpty()
            val frameworkMissing = detail.optBoolean("framework_missing", false)
            val measuredDims = dims.count { !it.isNull("score") }
            val pendingAbilities = (row.optInt("total_abilities", 0) - row.optInt("tested_abilities", 0)).coerceAtLeast(0)
            val lastDay = remember(comp, cid) {
                val evMap = comp.optJSONObject("evidence") ?: JSONObject()
                var maxD = ""
                evMap.keys().forEach { k ->
                    val ev = evMap.optJSONObject(k) ?: return@forEach
                    if (!ev.optBoolean("voided") && ev.optString("course_id") == cid) {
                        val d = ev.optString("submitted_day")
                        if (d > maxD) maxD = d
                    }
                }
                maxD
            }
            val focusNames = dims.flatMap { it.optJSONArray("sub_abilities")?.objects().orEmpty() }
                .filter { it.optString("status") in listOf("待复验", "有失误记录") }
                .map { it.optString("name") }
                .take(2)
            OitCard(modifier = Modifier.clickable { onSelectCourse(cid) }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(cname, Modifier.weight(1f), color = o.text, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    Dim(if (frameworkMissing) "待生成体系" else "查看详情", color = if (frameworkMissing) o.warn else o.accent, size = 12)
                }
                Spacer(Modifier.height(6.dp))
                if (frameworkMissing) {
                    Dim("素养体系待生成，点此进入生成。", size = 13)
                } else {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Dim("已测维度 $measuredDims/${dims.size}", size = 13)
                        Dim("待测子能力 $pendingAbilities", size = 13)
                        Dim("最近复盘 ${lastDay.ifBlank { "暂无" }}", size = 13)
                    }
                    if (focusNames.isNotEmpty()) {
                        Spacer(Modifier.height(4.dp))
                        Dim("建议关注 · ${focusNames.joinToString("、")}", color = o.warn, size = 13)
                    }
                }
            }
        }
        return
    }

    // 单学科素养画像
    val savedFw = remember(comp, courseId) { frameworkFor(comp, courseId) }
    val hasSavedFw = savedFw != null
    val curriculum = remember(courseId) { CourseCatalog.curriculum(courseId) }
    val chapters = curriculum?.topics.orEmpty()
    var chapterId by rememberSaveable(courseId) { mutableStateOf("") }
    var showBaseline by rememberSaveable { mutableStateOf(true) }
    var showTarget by rememberSaveable { mutableStateOf(true) }
    var expandedDimId by rememberSaveable(courseId) { mutableStateOf("") }

    fun triggerGenerateFramework() {
        generating = true
        status = ""
        statusError = false
        statusCourse = courseId
        scope.launch {
            try {
                val outline = curriculum?.topics.orEmpty().joinToString("\n") { "${it.id} ${it.title}：${it.outline}" }
                val oldFw = comp.optJSONObject("frameworks")?.optJSONObject(courseId)
                val aiProfile = pickAiProfile(store, "teacher")
                val (nextFw, err) = withContext(Dispatchers.IO) {
                    val forbidden = collectForbiddenTitles(store, courseId)
                    CompetencyFramework.generateWithModel(
                        courseId = courseId,
                        outlineText = outline,
                        oldFw = oldFw,
                        chat = { sys, usr ->
                            Ai.chatMessages(aiProfile.copy(task = "素养框架", taskEffort = "high"), sys, listOf("user" to usr), maxTokens = 4000, temperature = 0.2)
                        },
                        forbiddenTitles = forbidden,
                    )
                }
                if (err.isNotEmpty() || nextFw == null) {
                    status = err.ifBlank { "生成素养体系失败" }
                    statusError = true
                } else {
                    val ok = withContext(Dispatchers.IO) { store.saveCompetencyFramework(courseId, nextFw) }
                    if (ok) {
                        status = "已保存素养体系 v${nextFw.optInt("version", 1)}"
                        statusError = false
                        onMutated()
                    } else {
                        status = "素养体系保存失败"
                        statusError = true
                    }
                }
            } catch (c: CancellationException) {
                throw c
            } catch (e: Exception) {
                status = e.message ?: "生成素养体系失败"
                statusError = true
            } finally {
                generating = false
            }
        }
    }

    fun triggerArchiveLegacy() {
        status = ""
        statusError = false
        statusCourse = courseId
        scope.launch {
            val count = withContext(Dispatchers.IO) {
                val lpSnapshot = JSONObject()
                for (topic in chapters) {
                    val track = store.gaokaoTrack(courseId, topic)
                    val lessonsObj = JSONObject()
                    for (ls in track.lessons) {
                        lessonsObj.put(
                            ls.id,
                            JSONObject()
                                .put("status", ls.status)
                                .put("note", ls.note)
                                .put("level", ls.mastery.optInt("level", 0)),
                        )
                    }
                    lpSnapshot.put(topic.id, JSONObject().put("lessons", lessonsObj))
                }
                val copy = store.competency()
                val archived = CompetencyEvidence.migrateLegacyRecords(copy, courseId, lpSnapshot)
                if (store.saveCompetency(copy)) archived else -1
            }
            if (count >= 0) {
                status = "已只读归档 $count 条旧课时记录"
                statusError = false
                onMutated()
            } else {
                status = "归档保存失败"
                statusError = true
            }
        }
    }

    if (savedFw == null) {
        OitCard {
            Heading("${courseNameOf(courseId, courses)} · 素养体系待生成")
            Dim("尚未建立独立的长期素养评价体系。浏览本页不会自动调用模型，点击下方按钮可基于学科核心能力生成。", size = 13)
            Spacer(Modifier.height(10.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                AccentButton(if (generating) "生成中…" else "生成素养体系", !generating) {
                    triggerGenerateFramework()
                }
                PlainButton("归档旧课时记录", !generating) {
                    triggerArchiveLegacy()
                }
            }
            if (status.isNotBlank() && statusCourse == courseId) {
                Spacer(Modifier.height(6.dp))
                Dim(status, color = if (statusError) o.danger else o.accent, size = 13)
            }
        }
        return
    }

    val fw = savedFw

    val profile = remember(comp, courseId, startDay, endDay, chapterId) {
        CompetencyEvidence.computeProfile(comp, courseId, startDay, endDay, chapterId)
    }
    val baselineEnd = remember(startDay) {
        runCatching { LocalDate.parse(startDay).minusDays(1).toString() }.getOrDefault("")
    }
    val startProfile = remember(comp, courseId, baselineEnd, chapterId) {
        if (baselineEnd.isBlank()) null else CompetencyEvidence.computeProfile(comp, courseId, "", baselineEnd, chapterId)
    }

    // 目标等级
    val targetLevelRank = remember(fw, chapterId) {
        val ct = fw.optJSONObject("chapter_targets") ?: JSONObject()
        if (chapterId.isNotBlank()) {
            CompetencyFramework.levelRank(ct.optJSONObject(chapterId)?.optString("target_level"))
                .takeIf { it > 0 } ?: 3
        } else {
            val ranks = ct.keys().asSequence().mapNotNull { k ->
                CompetencyFramework.levelRank(ct.optJSONObject(k)?.optString("target_level")).takeIf { it > 0 }
            }.toList()
            if (ranks.isEmpty()) 3 else ranks.maxOrNull() ?: 3
        }
    }

    // 按子能力整理代表证据、错因与最近日期
    data class EvStats(val lastDay: String, val sampleText: String, val recentCauses: List<String>)
    val evByAbility = remember(comp, courseId, chapterId) {
        val evMap = comp.optJSONObject("evidence") ?: JSONObject()
        val grouped = mutableMapOf<String, MutableList<JSONObject>>()
        evMap.keys().forEach { k ->
            val ev = evMap.optJSONObject(k) ?: return@forEach
            if (ev.optBoolean("voided")) return@forEach
            if (ev.optString("course_id") != courseId) return@forEach
            if (chapterId.isNotBlank() && ev.optString("chapter_id") != chapterId) return@forEach
            val aid = ev.optString("ability_id")
            if (aid.isNotBlank()) grouped.getOrPut(aid) { mutableListOf() }.add(ev)
        }
        grouped.mapValues { (_, list) ->
            val sorted = list.sortedByDescending { it.optLong("submitted_at", 0L) }
            val last = sorted.firstOrNull()?.optString("submitted_day").orEmpty()
            val sample = sorted.firstNotNullOfOrNull { it.optString("evidence_text").takeIf { t -> t.isNotBlank() } }.orEmpty()
            val causes = sorted.filter { !it.optBoolean("passed") }
                .map { it.optString("cause") }
                .filter { it.isNotBlank() }
                .distinct()
                .take(3)
            EvStats(last, sample, causes)
        }
    }

    // 框架操作卡片
    OitCard {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.weight(1f)) {
                Heading("${courseNameOf(courseId, courses)} · 素养体系 v${fw.optInt("version", 1)}")
                Dim(
                    "已保存 · 已测 ${profile.optInt("tested_abilities", 0)}/${profile.optInt("total_abilities", 0)} 项",
                    size = 13,
                )
            }
        }
        Spacer(Modifier.height(8.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            AccentButton(if (generating) "更新中…" else "更新素养体系", !generating) {
                triggerGenerateFramework()
            }
            PlainButton("全面诊断", !generating) { showDiagnosisDialog = true }
            PlainButton("归档旧课时记录", !generating) {
                triggerArchiveLegacy()
            }
        }
        if (status.isNotBlank()) {
            Spacer(Modifier.height(6.dp))
            Dim(status, color = if (statusError) o.danger else o.accent, size = 13)
        }
    }

    // 章节筛选与雷达图层开关
    OitCard {
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            FilterPill("全部章节", chapterId.isBlank()) { chapterId = "" }
            chapters.forEach { t ->
                FilterPill(t.id, chapterId == t.id) { chapterId = t.id }
            }
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { showBaseline = !showBaseline }) {
                Checkbox(showBaseline, { showBaseline = it })
                Text("期初基准线", color = RadarBaselineGrey, fontSize = 13.sp)
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { showTarget = !showTarget }) {
                Checkbox(showTarget, { showTarget = it })
                Text("章节目标线", color = RadarTargetGold, fontSize = 13.sp)
            }
        }
    }

    // 雷达图（< 3 有效维度时退化为列表）
    val dims = profile.optJSONArray("dimensions")?.objects().orEmpty()
    val startDims = startProfile?.optJSONArray("dimensions")?.objects().orEmpty().associateBy { it.optString("id") }
    val useListFallback = profile.optBoolean("use_list_fallback", true)

    OitCard {
        Heading("能力维度画像")
        if (useListFallback) {
            Dim("有效维度不足 3 项，以列表展示", color = o.dim, size = 13)
            Spacer(Modifier.height(6.dp))
            dims.forEach { dim ->
                val score = if (dim.isNull("score")) null else dim.optDouble("score")
                Row(
                    Modifier.fillMaxWidth().padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(dim.optString("name"), Modifier.weight(1f), color = o.text, fontWeight = FontWeight.Medium)
                    Text(
                        if (score == null) "待测" else "${romanLevel(dim.optString("level"))} (${"%.1f".format(score)})",
                        color = if (score == null) o.dim else o.accent,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                HorizontalDivider(color = o.border)
            }
        } else {
            val labels = dims.map { it.optString("name") }
            val endVals = dims.map { if (it.isNull("score")) null else it.optDouble("score") }
            val startVals = dims.map { d ->
                val sd = startDims[d.optString("id")]
                if (sd == null || sd.isNull("score")) null else sd.optDouble("score")
            }
            val targetVals = dims.map { targetLevelRank.toDouble() }
            RadarChartCanvas(
                labels = labels,
                endValues = endVals,
                startValues = startVals,
                targetValues = targetVals,
                showBaseline = showBaseline,
                showTarget = showTarget,
                accentColor = o.subjectColor(courseId),
                labelColor = o.text,
                gridColor = o.border,
                modifier = Modifier.fillMaxWidth().aspectRatio(1.05f).padding(vertical = 6.dp),
            )
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                LegendChip("期末估值", o.subjectColor(courseId))
                if (showBaseline) LegendChip("期初基准", RadarBaselineGrey)
                if (showTarget) LegendChip("目标 ${romanLevel(CompetencyFramework.rankToLevel(targetLevelRank))}", RadarTargetGold)
            }
        }
    }

    // 维度列表与展开子能力
    dims.forEach { dim ->
        val did = dim.optString("id")
        val expanded = expandedDimId == did
        val dimLevel = romanLevel(dim.optString("level"))
        val dimStatus = dim.optString("status", "待测")
        val covPct = (dim.optDouble("coverage_ratio", 0.0) * 100.0).roundToInt()
        val subs = dim.optJSONArray("sub_abilities")?.objects().orEmpty()
        val obsTotal = subs.sumOf { it.optInt("observation_count", 0) }
        val lastDay = subs.mapNotNull { evByAbility[it.optString("id")]?.lastDay?.takeIf { d -> d.isNotBlank() } }.maxOrNull().orEmpty()

        OitCard {
            Row(
                Modifier
                    .fillMaxWidth()
                    .clickable { expandedDimId = if (expanded) "" else did },
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(dim.optString("name"), color = o.text, fontWeight = FontWeight.Bold, fontSize = 15.sp)
                    Spacer(Modifier.height(3.dp))
                    Dim("覆盖率 $covPct% · 样本 $obsTotal · 最近 ${lastDay.ifBlank { "无" }}", size = 12)
                }
                StatusBadge(if (dim.isNull("score")) "待测" else "$dimLevel · $dimStatus", dimStatus)
            }
            if (expanded) {
                Spacer(Modifier.height(10.dp))
                HorizontalDivider(color = o.border)
                subs.forEach { sub ->
                    val aid = sub.optString("id")
                    val (_, fwAb) = CompetencyFramework.findAbility(fw, aid)
                    val evStats = evByAbility[aid]
                    var showCriteria by remember(aid) { mutableStateOf(false) }
                    Column(Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(sub.optString("name"), Modifier.weight(1f), color = o.text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                            StatusBadge(sub.optString("status", "待测"), sub.optString("status", "待测"))
                        }
                        Spacer(Modifier.height(4.dp))
                        val prel = romanLevel(sub.optString("preliminary_level"))
                        val conf = romanLevel(sub.optString("confirmed_level"))
                        Dim(
                            "初步 $prel · 确认 $conf · 独立 ${sub.optInt("independent_count", 0)} · 辅助 ${sub.optInt("assisted_count", 0)}",
                            size = 12,
                        )
                        if (!evStats?.sampleText.isNullOrBlank()) {
                            Spacer(Modifier.height(3.dp))
                            Dim("代表证据：${evStats?.sampleText}", color = o.text, size = 12)
                        }
                        if (!evStats?.recentCauses.isNullOrEmpty()) {
                            Spacer(Modifier.height(3.dp))
                            Dim("近期错因：${evStats?.recentCauses?.joinToString("、")}", color = o.danger, size = 12)
                        }
                        val criteria = fwAb?.optJSONObject("criteria")
                        val observableBehaviors = fwAb?.optJSONArray("observable_behaviors")?.strings().orEmpty().filter { it.isNotBlank() }
                        val assessmentMethods = fwAb?.optJSONArray("assessment_methods")?.strings().orEmpty().filter { it.isNotBlank() }
                        val typicalMistakes = fwAb?.optJSONArray("typical_mistakes")?.strings().orEmpty().filter { it.isNotBlank() }
                        if (observableBehaviors.isNotEmpty()) {
                            Spacer(Modifier.height(3.dp))
                            Dim("可观测行为：${observableBehaviors.joinToString("；")}", size = 12)
                        }
                        if (assessmentMethods.isNotEmpty()) {
                            Spacer(Modifier.height(3.dp))
                            Dim("测评方式：${assessmentMethods.joinToString("；")}", size = 12)
                        }
                        if (typicalMistakes.isNotEmpty()) {
                            Spacer(Modifier.height(3.dp))
                            Dim("典型失误：${typicalMistakes.joinToString("；")}", color = o.warn, size = 12)
                        }
                        if (criteria != null) {
                            Spacer(Modifier.height(4.dp))
                            PlainButton(if (showCriteria) "收起标准" else "判定标准") { showCriteria = !showCriteria }
                            if (showCriteria) {
                                CompetencyFramework.LEVELS.forEach { lv ->
                                    Dim("${romanLevel(lv)}：${criteria.optString(lv)}", size = 12)
                                }
                            }
                        }
                        Spacer(Modifier.height(6.dp))
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            PlainButton("针对性训练") {
                                onLaunchTraining(
                                    ReportLaunchConfig(
                                        courseId = courseId,
                                        scope = "ability",
                                        scopeIds = listOf(aid),
                                        abilityIds = listOf(aid),
                                        mode = "practice",
                                        reason = "针对「${sub.optString("name")}」训练",
                                    ),
                                )
                            }
                            AccentButton("独立检验") {
                                onLaunchTraining(
                                    ReportLaunchConfig(
                                        courseId = courseId,
                                        scope = "ability",
                                        scopeIds = listOf(aid),
                                        abilityIds = listOf(aid),
                                        mode = "independent",
                                        reason = "独立检验「${sub.optString("name")}」",
                                    ),
                                )
                            }
                        }
                    }
                    HorizontalDivider(color = o.border.copy(alpha = 0.6f))
                }
            }
        }
    }

    if (showDiagnosisDialog) {
        var qCap by remember { mutableStateOf("8") }
        var minCap by remember { mutableStateOf("20") }
        AlertDialog(
            onDismissRequest = { showDiagnosisDialog = false },
            title = { Text("全面诊断预算") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = qCap,
                        onValueChange = { qCap = it.filter(Char::isDigit).take(3) },
                        label = { Text("题量上限") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = minCap,
                        onValueChange = { minCap = it.filter(Char::isDigit).take(3) },
                        label = { Text("时长上限（分钟）") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                AccentButton("开始诊断") {
                    showDiagnosisDialog = false
                    onLaunchTraining(
                        ReportLaunchConfig(
                            courseId = courseId,
                            scope = "diagnosis",
                            scopeIds = if (chapterId.isNotBlank()) listOf(chapterId) else emptyList(),
                            mode = "independent",
                            budgetQuestions = qCap.toIntOrNull()?.coerceAtLeast(1) ?: 8,
                            budgetMinutes = minCap.toIntOrNull()?.coerceAtLeast(1) ?: 20,
                            reason = "全面诊断摸底",
                        ),
                    )
                }
            },
            dismissButton = { PlainButton("取消") { showDiagnosisDialog = false } },
        )
    }
}

@Composable
private fun LegendChip(label: String, color: Color) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        Box(Modifier.size(9.dp).clip(CircleShape).background(color))
        Dim(label, size = 12)
    }
}

@Composable
private fun StatusBadge(text: String, status: String) {
    val o = LocalOit.current
    val bg = when (status) {
        "已确认" -> SoftGreenBg
        "有失误记录" -> o.dangerBg
        "待复验" -> Color(0xFFF6EFE0)
        else -> o.border.copy(alpha = 0.5f)
    }
    val fg = when (status) {
        "已确认" -> o.success
        "有失误记录" -> o.danger
        "待复验" -> o.warn
        else -> o.dim
    }
    Surface(color = bg, shape = RoundedCornerShape(12.dp)) {
        Text(
            text = text,
            color = fg,
            fontSize = 12.sp,
            fontWeight = FontWeight.Medium,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReportCommentaryTab(
    store: CourseProgressStore,
    comp: JSONObject,
    courses: List<CourseDefinition>,
    courseId: String,
    initialPreset: String,
    startDay: String,
    endDay: String,
    sessionId: String,
    onMutated: () -> Unit,
    onLaunchTraining: (ReportLaunchConfig) -> Unit,
) {
    val o = LocalOit.current
    val scope = rememberCoroutineScope()
    var reportType by rememberSaveable(initialPreset) { mutableStateOf(presetToReportType(initialPreset)) }
    var focusQuestion by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var errorMsg by remember { mutableStateOf("") }
    var activeReport by remember { mutableStateOf<JSONObject?>(null) }
    var confirmLaunch by remember { mutableStateOf<ReportLaunchConfig?>(null) }

    val effectiveSessionId = if (reportType == "session") sessionId else ""
    val previewStats = remember(comp, courseId, reportType, startDay, endDay, effectiveSessionId) {
        LearningReport.computeOverview(
            comp = comp,
            courseId = courseId,
            preset = if (reportType == "session") "session" else "custom",
            startDay = startDay,
            endDay = endDay,
            sessionId = effectiveSessionId,
        )
    }
    val validCount = previewStats.optInt("completed_questions", 0)
    val existingReport = remember(comp, courseId, reportType, startDay, endDay, effectiveSessionId, focusQuestion) {
        val reps = comp.optJSONObject("reports") ?: return@remember null
        var hit: JSONObject? = null
        reps.keys().forEach { k ->
            val r = reps.optJSONObject(k) ?: return@forEach
            if (r.optString("course_id") == courseId &&
                r.optString("report_type") == reportType &&
                r.optString("start_day") == startDay &&
                r.optString("end_day") == endDay &&
                r.optString("session_id") == effectiveSessionId &&
                r.optString("focus_question") == focusQuestion.trim()
            ) {
                hit = r
            }
        }
        hit
    }
    val displayReport = activeReport?.takeIf {
        it.optString("course_id") == courseId &&
            it.optString("report_type") == reportType &&
            it.optString("start_day") == startDay &&
            it.optString("end_day") == endDay &&
            it.optString("session_id") == effectiveSessionId &&
            it.optString("focus_question") == focusQuestion.trim()
    } ?: existingReport

    OitCard {
        Heading("报告范围")
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            listOf("session", "daily", "weekly", "monthly", "custom").forEach { t ->
                FilterPill(reportTypeLabel(t), reportType == t) { reportType = t }
            }
        }
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(
            value = focusQuestion,
            onValueChange = { focusQuestion = it.take(200) },
            label = { Text("关注问题（选填）") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            enabled = !busy,
        )
        Spacer(Modifier.height(10.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Dim("学科：${courseNameOf(courseId, courses)}", size = 13)
            Dim("区间：$startDay ~ $endDay", size = 13)
            Dim("有效题数：$validCount", size = 13)
            Dim(if (existingReport != null) "已有报告" else "未生成", color = if (existingReport != null) o.accent else o.dim, size = 13)
        }
        Spacer(Modifier.height(10.dp))
        AccentButton(
            text = when {
                busy -> "生成中…"
                existingReport != null -> "重新生成"
                else -> "生成评语"
            },
            enabled = !busy && validCount > 0,
            modifier = Modifier.fillMaxWidth(),
        ) {
            busy = true
            errorMsg = ""
            val force = existingReport != null
            val fq = focusQuestion.trim()
            scope.launch {
                try {
                    val (rep, created, err) = withContext(Dispatchers.IO) {
                        val copy = store.competency()
                        val settings = store.teacherSettings()
                        val aiProfile = pickAiProfile(store, "teacher")
                        LearningReport.generateCommentary(
                            comp = copy,
                            courseId = courseId,
                            reportType = reportType,
                            startDay = startDay,
                            endDay = endDay,
                            sessionId = effectiveSessionId,
                            focusQuestion = fq,
                            teacherStyle = settings.optString("style"),
                            forceRegenerate = force,
                            chat = { sys, usr ->
                                Ai.chatMessages(aiProfile.copy(task = "学习报告评语", taskEffort = "medium"), sys, listOf("user" to usr), maxTokens = 2500, temperature = 0.25)
                            },
                        )
                    }
                    if (err.isNotEmpty() || rep == null) {
                        errorMsg = err.ifBlank { "生成评语失败" }
                    } else {
                        if (created) {
                            withContext(Dispatchers.IO) { store.saveLearningReport(rep) }
                        }
                        activeReport = rep
                        onMutated()
                    }
                } catch (c: CancellationException) {
                    throw c
                } catch (e: Exception) {
                    errorMsg = e.message ?: "生成评语失败"
                } finally {
                    busy = false
                }
            }
        }
        if (validCount == 0) {
            Spacer(Modifier.height(6.dp))
            Dim("当前区间暂无有效作答记录", color = o.warn, size = 13)
        }
        if (errorMsg.isNotBlank()) {
            Spacer(Modifier.height(6.dp))
            Dim(errorMsg, color = o.danger, size = 13)
        }
    }

    if (displayReport != null) {
        val tc = displayReport.optJSONObject("teacher_commentary") ?: JSONObject()
        val progress = tc.optString("progress")
        val issues = tc.optString("issues")
        val suggestion = tc.optString("suggestion")
        val fullText = tc.optString("full_text")
        val cited = displayReport.optJSONArray("cited_evidence_ids")?.strings().orEmpty()
        val rec = displayReport.optJSONObject("recommended_training")
        val stale = displayReport.optBoolean("stale_by_regrade", false)

        OitCard {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Heading("教师评语", Modifier.weight(1f))
                if (stale) {
                    Surface(color = o.dangerBg, shape = RoundedCornerShape(10.dp)) {
                        Text(
                            "相关作答已更正",
                            color = o.danger,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                        )
                    }
                }
            }
            if (progress.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text("可核对的进步", color = o.success, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                Text(progress, color = o.text, fontSize = 14.sp, lineHeight = 21.sp)
            }
            if (issues.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text("仍存在的问题", color = o.danger, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                Text(issues, color = o.text, fontSize = 14.sp, lineHeight = 21.sp)
            }
            if (suggestion.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text("训练建议", color = o.accent, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                Text(suggestion, color = o.text, fontSize = 14.sp, lineHeight = 21.sp)
            }
            if (progress.isBlank() && issues.isBlank() && suggestion.isBlank() && fullText.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(fullText, color = o.text, fontSize = 14.sp, lineHeight = 21.sp)
            }
            if (cited.isNotEmpty()) {
                Spacer(Modifier.height(10.dp))
                Dim("引用证据（${cited.size}）：${cited.take(8).joinToString("、")}${if (cited.size > 8) " …" else ""}", size = 12)
            }
            if (rec != null) {
                Spacer(Modifier.height(10.dp))
                val fallbackCourse = if (courseId != "all") courseId else courses.firstOrNull()?.id.orEmpty()
                val cfg = jsonObjToLaunchConfig(rec, fallbackCourse)
                AccentButton("按建议训练", enabled = cfg.courseId.isNotBlank(), modifier = Modifier.fillMaxWidth()) {
                    confirmLaunch = cfg
                }
            }
        }
    }

    val pending = confirmLaunch
    if (pending != null) {
        val fw = frameworkFor(comp, pending.courseId)
        val abMap = abilityNameMap(fw)
        val abLabels = pending.abilityIds.map { abMap[it] ?: it }.ifEmpty { listOf("自动匹配") }
        AlertDialog(
            onDismissRequest = { confirmLaunch = null },
            title = { Text("确认按建议训练") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("学科：${courseNameOf(pending.courseId, courses)}", color = o.text)
                    Text("范围：${scopeLabel(pending.scope)}", color = o.text)
                    Text("能力项：${abLabels.joinToString("、")}", color = o.text)
                    Text("难度：${pending.difficultyRange.first}–${pending.difficultyRange.second}", color = o.text)
                    Text("新颖度：${pending.noveltyRange.first}–${pending.noveltyRange.second}", color = o.text)
                    Text("模式：${modeLabel(pending.mode)}", color = o.text)
                    if (pending.reason.isNotBlank()) Text(pending.reason, color = o.dim, fontSize = 13.sp)
                }
            },
            confirmButton = {
                AccentButton("开始训练") {
                    confirmLaunch = null
                    onLaunchTraining(pending)
                }
            },
            dismissButton = { PlainButton("取消") { confirmLaunch = null } },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReportHistoryTab(
    comp: JSONObject,
    courses: List<CourseDefinition>,
    initialCourseId: String,
) {
    val o = LocalOit.current
    var filterCourse by rememberSaveable(initialCourseId) { mutableStateOf(initialCourseId) }
    var filterType by rememberSaveable { mutableStateOf("") }
    var expandedId by rememberSaveable { mutableStateOf("") }
    val selectedIds = remember { mutableStateListOf<String>() }

    val reports = remember(comp, filterCourse, filterType) {
        LearningReport.listReports(comp, courseId = filterCourse, reportType = filterType).objects()
    }

    OitCard {
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            FilterPill("全部学科", filterCourse == "all") { filterCourse = "all" }
            courses.forEach { c ->
                FilterPill(c.name, filterCourse == c.id) { filterCourse = c.id }
            }
        }
        Spacer(Modifier.height(6.dp))
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            FilterPill("全部类型", filterType.isBlank()) { filterType = "" }
            listOf("session", "daily", "weekly", "monthly", "custom").forEach { t ->
                FilterPill(reportTypeLabel(t), filterType == t) { filterType = t }
            }
        }
    }

    // 选中 2 份时展示本地对比卡片（0 AI 调用）
    if (selectedIds.size == 2) {
        val repA = reports.firstOrNull { it.optString("id") == selectedIds[0] }
        val repB = reports.firstOrNull { it.optString("id") == selectedIds[1] }
        if (repA != null && repB != null) {
            val cmp = remember(repA, repB) { LearningReport.compareReports(repA, repB) }
            val indDelta = if (cmp.isNull("independent_rate_delta_pp")) null else cmp.optDouble("independent_rate_delta_pp")
            val revDelta = if (cmp.isNull("review_rate_delta_pp")) null else cmp.optDouble("review_rate_delta_pp")
            val qDelta = cmp.optInt("completed_questions_delta", 0)
            val dDelta = cmp.optLong("active_duration_delta_ms", 0L)
            val shifted = cmp.optBoolean("composition_shifted", false)
            OitCard(border = o.accent) {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                    Heading("报告对比", Modifier.weight(1f))
                    PlainButton("清除") { selectedIds.clear() }
                }
                Dim("${repA.optString("start_day")}~${repA.optString("end_day")} → ${repB.optString("start_day")}~${repB.optString("end_day")}", size = 12)
                Spacer(Modifier.height(6.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Dim("题数变化 ${if (qDelta > 0) "+" else ""}$qDelta", color = o.text, size = 13)
                    Dim("时长变化 ${if (dDelta >= 0) "+" else "-"}${formatDurationMs(kotlin.math.abs(dDelta))}", color = o.text, size = 13)
                    if (indDelta != null) Dim("独立通过率 ${ppText(indDelta)}", color = if (indDelta >= 0) o.success else o.danger, size = 13)
                    if (revDelta != null) Dim("复验通过率 ${ppText(revDelta)}", color = if (revDelta >= 0) o.success else o.danger, size = 13)
                }
                if (shifted && cmp.optString("neutral_notice").isNotBlank()) {
                    Spacer(Modifier.height(6.dp))
                    Dim(cmp.optString("neutral_notice"), color = o.warn, size = 12)
                }
            }
        }
    }

    if (reports.isEmpty()) {
        OitCard { Dim("暂无历史报告") }
        return
    }

    reports.forEach { rep ->
        val rid = rep.optString("id")
        val snap = rep.optJSONObject("stats_snapshot") ?: JSONObject()
        val tc = rep.optJSONObject("teacher_commentary") ?: JSONObject()
        val fwObj = rep.optJSONObject("framework_version")
        val fwVerText = fwObj?.keys()?.asSequence()?.joinToString(", ") { "$it v${fwObj.optInt(it, 1)}" }.orEmpty()
        val stale = rep.optBoolean("stale_by_regrade", false)
        val checked = rid in selectedIds
        val expanded = expandedId == rid
        val snippet = tc.optString("progress").ifBlank { tc.optString("full_text") }.take(90)

        OitCard(modifier = Modifier.clickable { expandedId = if (expanded) "" else rid }) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Checkbox(
                    checked = checked,
                    onCheckedChange = { on ->
                        if (on) {
                            if (selectedIds.size >= 2) selectedIds.removeAt(0)
                            selectedIds.add(rid)
                        } else {
                            selectedIds.remove(rid)
                        }
                    },
                )
                Column(Modifier.weight(1f)) {
                    Text(
                        "${courseNameOf(rep.optString("course_id"), courses)} · ${reportTypeLabel(rep.optString("report_type"))}",
                        color = o.text,
                        fontWeight = FontWeight.Bold,
                        fontSize = 14.sp,
                    )
                    Dim("${rep.optString("start_day")} ~ ${rep.optString("end_day")}", size = 12)
                }
                if (stale) {
                    Surface(color = o.dangerBg, shape = RoundedCornerShape(10.dp)) {
                        Text(
                            "相关作答已更正",
                            color = o.danger,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                        )
                    }
                }
            }
            Spacer(Modifier.height(4.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Dim("完成 ${snap.optInt("completed_questions", 0)} 题", size = 12)
                Dim("独立通过 ${snap.optString("independent_part_rate_label", "暂无独立检验")}", size = 12)
                Dim("时长 ${if (snap.optBoolean("duration_missing")) "记录缺失" else formatDurationMs(snap.optLong("active_duration_ms", 0L))}", size = 12)
                if (fwVerText.isNotBlank()) Dim("体系 $fwVerText", size = 12)
            }
            if (!expanded && snippet.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                Dim(snippet, size = 13)
            }
            if (expanded) {
                Spacer(Modifier.height(8.dp))
                HorizontalDivider(color = o.border)
                Spacer(Modifier.height(6.dp))
                if (tc.optString("progress").isNotBlank()) Dim("进步：${tc.optString("progress")}", color = o.text, size = 13)
                if (tc.optString("issues").isNotBlank()) Dim("问题：${tc.optString("issues")}", color = o.text, size = 13)
                if (tc.optString("suggestion").isNotBlank()) Dim("建议：${tc.optString("suggestion")}", color = o.text, size = 13)
                if (tc.optString("progress").isBlank() && tc.optString("issues").isBlank() && tc.optString("suggestion").isBlank()) {
                    Dim(tc.optString("full_text"), color = o.text, size = 13)
                }
            }
        }
    }
}

@Composable
private fun DrillDownDialog(
    comp: JSONObject,
    courses: List<CourseDefinition>,
    courseId: String,
    preset: String,
    startDay: String,
    endDay: String,
    sessionId: String,
    filter: DrillFilter,
    onDismiss: () -> Unit,
    onRegrade: (JSONObject) -> Unit,
) {
    val o = LocalOit.current
    val items = remember(comp, courseId, preset, startDay, endDay, sessionId, filter) {
        val evMap = comp.optJSONObject("evidence") ?: JSONObject()
        val out = mutableListOf<JSONObject>()
        evMap.keys().forEach { k ->
            val ev = evMap.optJSONObject(k) ?: return@forEach
            val cid = ev.optString("course_id")
            if (filter.courseId.isNotBlank()) {
                if (cid != filter.courseId) return@forEach
            } else if (courseId != "all" && cid != courseId) return@forEach
            if (preset == "session" && sessionId.isNotBlank()) {
                if (ev.optString("session_id") != sessionId) return@forEach
            } else {
                val d = ev.optString("submitted_day").ifBlank {
                    val ts = ev.optLong("submitted_at", 0L)
                    if (ts > 0L) CompetencyEvidence.localDayFromMs(ts) else ""
                }
                if (filter.day.isNotBlank()) {
                    if (d != filter.day) return@forEach
                } else {
                    if (startDay.isNotBlank() && d < startDay) return@forEach
                    if (endDay.isNotBlank() && d > endDay) return@forEach
                }
            }
            if (filter.cause.isNotBlank() && ev.optString("cause") != filter.cause) return@forEach
            if (filter.difficultyBucket.isNotBlank() && bucketOf(ev.optInt("difficulty", 50)) != filter.difficultyBucket) return@forEach
            if (filter.noveltyBucket.isNotBlank() && bucketOf(ev.optInt("novelty", 50)) != filter.noveltyBucket) return@forEach
            out.add(ev)
        }
        out.sortByDescending { it.optLong("submitted_at", 0L) }
        out
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(filter.title) },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 420.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (items.isEmpty()) {
                    Dim("暂无匹配记录")
                } else {
                    items.forEach { ev ->
                        val cid = ev.optString("course_id")
                        val abName = remember(comp, cid, ev.optString("ability_id")) {
                            abilityNameMap(frameworkFor(comp, cid))[ev.optString("ability_id")] ?: ev.optString("ability_id")
                        }
                        val passed = ev.optBoolean("passed", false)
                        val voided = ev.optBoolean("voided", false)
                        OitCard {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(
                                    abName.ifBlank { ev.optString("question_id") },
                                    Modifier.weight(1f),
                                    color = o.text,
                                    fontWeight = FontWeight.SemiBold,
                                    fontSize = 13.sp,
                                )
                                Text(
                                    when {
                                        voided -> "已作废"
                                        passed -> "通过"
                                        else -> "未通过"
                                    },
                                    color = when {
                                        voided -> o.dim
                                        passed -> o.success
                                        else -> o.danger
                                    },
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.SemiBold,
                                )
                            }
                            Dim(
                                "${courseNameOf(cid, courses)} · ${ev.optString("submitted_day")} · ${modeLabel(ev.optString("effective_mode"))} · rev ${ev.optLong("rev", 1L)}",
                                size = 11,
                            )
                            if (ev.optString("cause").isNotBlank()) Dim("错因：${ev.optString("cause")}", color = o.danger, size = 12)
                            if (ev.optString("evidence_text").isNotBlank()) Dim(ev.optString("evidence_text"), color = o.text, size = 12)
                            Spacer(Modifier.height(4.dp))
                            PlainButton("重判") { onRegrade(ev) }
                        }
                    }
                }
            }
        },
        confirmButton = { PlainButton("关闭", onClick = onDismiss) },
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RegradeDialog(
    evidence: JSONObject,
    store: CourseProgressStore,
    onDismiss: () -> Unit,
    onSaved: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var passed by remember(evidence) { mutableStateOf(evidence.optBoolean("passed", false)) }
    var cause by remember(evidence) { mutableStateOf(evidence.optString("cause")) }
    var text by remember(evidence) { mutableStateOf(evidence.optString("evidence_text")) }
    var voided by remember(evidence) { mutableStateOf(evidence.optBoolean("voided", false)) }
    var saving by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("重判作答证据") },
        text = {
            Column(
                Modifier.fillMaxWidth().heightIn(max = 400.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Segmented(
                    listOf("pass" to "通过", "fail" to "未通过"),
                    if (passed) "pass" else "fail",
                ) { passed = it == "pass" }
                if (!passed && !voided) {
                    Dim("错因", size = 12)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        CourseMastery.causes.forEach { c ->
                            FilterPill(c, cause == c) { cause = c }
                        }
                    }
                }
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it.take(1000) },
                    label = { Text("证据说明") },
                    minLines = 2,
                    maxLines = 5,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { voided = !voided }) {
                    Checkbox(voided, { voided = it })
                    Text("作废本题记录")
                }
                if (err.isNotBlank()) Dim(err, color = LocalOit.current.danger, size = 12)
            }
        },
        confirmButton = {
            AccentButton(if (saving) "保存中…" else "确认重判", !saving) {
                saving = true
                err = ""
                scope.launch {
                    val updated = withContext(Dispatchers.IO) {
                        store.regradeCompetencyEvidence(
                            evidenceId = evidence.optString("id"),
                            passed = passed,
                            cause = if (passed) "" else cause.trim(),
                            evidenceText = text.trim(),
                            voided = voided,
                        )
                    }
                    saving = false
                    if (updated != null) onSaved() else err = "重判保存失败"
                }
            }
        },
        dismissButton = { PlainButton("取消", !saving) { onDismiss() } },
    )
}
