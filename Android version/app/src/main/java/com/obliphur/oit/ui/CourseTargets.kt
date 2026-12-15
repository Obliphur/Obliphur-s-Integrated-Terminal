package com.obliphur.oit.ui

import androidx.compose.foundation.layout.*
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
}

@Composable
internal fun TargetControls(target: CourseTargets, enabled: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(target.basic, target::toggle, enabled = enabled)
        Text(tr("基础模式"), color = LocalOit.current.text)
        if (target.basic) {
            Spacer(Modifier.width(8.dp))
            Dim(tr("上限 35 / 25（关闭后恢复原进度）"))
        }
    }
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
