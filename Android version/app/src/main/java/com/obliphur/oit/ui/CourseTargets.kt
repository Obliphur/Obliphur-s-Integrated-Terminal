package com.obliphur.oit.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.tr
import kotlin.math.roundToInt

/** 基础模式只限制有效值，关闭时保留原模块目标；直接读写 CourseProgressStore 参与双端同步。 */
internal class CourseTargets(private val id: String, private val unit: String) {
    private val store = CourseProgressStore(OitApp.instance.core.dir)
    private val init = store.gaokaoTargets(id, unit)
    var basic by mutableStateOf(init.first)
        private set
    private var difficulty by mutableIntStateOf(init.second)
    private var novelty by mutableIntStateOf(init.third)
    val level get() = if (basic) minOf(35, difficulty) else difficulty
    val creativity get() = if (basic) minOf(25, novelty) else novelty
    val label get() = (if (basic) tr("基础模式") + " · " else "") +
        tr("难度") + " $level · " + tr("创新度") + " $creativity"
    fun toggle(value: Boolean) {
        basic = value
        store.setGaokaoBasicMode(id, value)
    }
    fun setLevel(value: Int) { if (!basic) difficulty = value.coerceIn(0, 100) }
    fun setCreativity(value: Int) { if (!basic) novelty = value.coerceIn(0, 100) }
    fun save() {
        if (!basic) store.setGaokaoModuleTargets(id, unit, difficulty, novelty)
    }
    fun syncFromStore() {
        val latest = store.gaokaoTargets(id, unit)
        basic = latest.first
        difficulty = latest.second
        novelty = latest.third
    }
}

@Composable
internal fun TargetControls(target: CourseTargets, enabled: Boolean) {
    var showGuide by remember { mutableStateOf(false) }
    if (showGuide) {
        AlertDialog(
            onDismissRequest = { showGuide = false },
            title = { Text("难度 / 创新度区间参考") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    BandList("难度", target.level, difficultyBands)
                    BandList("创新度", target.creativity, noveltyBands)
                }
            },
            confirmButton = { TextButton(onClick = { showGuide = false }) { Text("关闭") } }
        )
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(target.basic, target::toggle, enabled = enabled)
        Text(tr("基础模式"), color = LocalOit.current.text)
        Spacer(Modifier.weight(1f))
        TextButton(onClick = { showGuide = true }) { Text("区间参考") }
    }
    if (target.basic) Dim(tr("上限 35 / 25（关闭后恢复原进度）"))
    Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        Column(Modifier.weight(1f)) {
            Dim(tr("难度") + "  " + target.level)
            Slider(target.level.toFloat(), { target.setLevel(it.roundToInt()) }, enabled = enabled && !target.basic,
                valueRange = 0f..(if (target.basic) 35f else 100f), onValueChangeFinished = target::save)
        }
        Column(Modifier.weight(1f)) {
            Dim(tr("创新度") + "  " + target.creativity)
            Slider(target.creativity.toFloat(), { target.setCreativity(it.roundToInt()) }, enabled = enabled && !target.basic,
                valueRange = 0f..(if (target.basic) 25f else 100f), onValueChangeFinished = target::save)
        }
    }
}

private data class TargetBand(val range: IntRange, val name: String, val description: String)

@Composable
private fun BandList(title: String, value: Int, bands: List<TargetBand>) {
    Text("$title · $value", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(vertical = 8.dp))
    bands.forEach { band ->
        val current = value in band.range
        Surface(
            color = if (current) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface,
            shape = MaterialTheme.shapes.small
        ) {
            Column(Modifier.fillMaxWidth().padding(8.dp)) {
                Text((if (current) "当前 · " else "") + band.name, style = MaterialTheme.typography.titleSmall)
                Text(band.description, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

private val difficultyBands = listOf(
    TargetBand(0..9, "课本直接应用（0–9）", "单一知识点、条件直给，完成基础概念或公式的直接识别与代入。"),
    TargetBand(10..19, "基础变式（10–19）", "单一核心知识点，增加一步简单变形或常见辨析，不设隐含陷阱。"),
    TargetBand(20..29, "基础巩固（20–29）", "对标常规基础题，需连续完成两步课内推理或基础计算。"),
    TargetBand(30..39, "低档综合（30–39）", "串联两个熟悉知识点，模型标准，计算量较小，侧重通法。"),
    TargetBand(40..49, "中档起步（40–49）", "需识别典型模型并组织完整步骤，包含一个常见易错点。"),
    TargetBand(50..59, "中档主力（50–59）", "对标新高考中档题，需多步推理、规范表达和边界检查。"),
    TargetBand(60..69, "中高档综合（60–69）", "跨知识点综合，需处理一个隐含条件、参数关系或分类讨论。"),
    TargetBand(70..79, "选填压轴 / 解答次压轴（70–79）", "多模块综合，出现临界状态或多分支讨论，区分度明显。"),
    TargetBand(80..89, "高阶压轴（80–89）", "深度建模或策略选择，需连续论证并综合多个关键结论。"),
    TargetBand(90..100, "顶档选拔（90–100）", "高阶构造、陌生条件转译或严密长链论证，定位全卷压轴最后一问。"),
)

private val noveltyBands = listOf(
    TargetBand(0..25, "经典母题 / 零包装（0–25）", "教材原题变式或传统标准模型，条件直给、设问常规，几乎不需要额外信息转译。"),
    TargetBand(26..50, "轻度情境 / 常规变式（26–50）", "结合常见生活/实验/工业背景，或采用逆向设问（改变已知与未知方向），但核心课内模型一眼可辨。"),
    TargetBand(51..75, "新情境迁移 / 反套路设问（51–75）", "引入真实科研/前沿科技/社会热点/跨模块融合背景，给出陌生图表或信息反应，需先提取信息、剥离包装再建模求解。"),
    TargetBand(76..100, "高阶新定义 / 开放探究（76–100）", "引入新定义概念、开放性实验/路线设计或批判性评价（如误差/漏洞诊断），彻底反机械模板，考查迁移创新。"),
)
