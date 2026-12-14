package com.obliphur.oit.ui

import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.tr
import kotlin.math.roundToInt

/** 基础模式只限制有效值，关闭时保留原模块目标。 */
internal class CourseTargets(private val id: String, unit: String) {
    private val prefs = OitApp.instance.getSharedPreferences("course_targets", Context.MODE_PRIVATE)
    private val prefix = "$id/$unit/"
    var basic by mutableStateOf(prefs.getBoolean("$id/basic", false))
        private set
    private var difficulty by mutableIntStateOf(prefs.getInt(prefix+"difficulty", 25))
    private var novelty by mutableIntStateOf(prefs.getInt(prefix+"novelty", 20))
    private var baseDifficulty by mutableIntStateOf(prefs.getInt(prefix+"baseDifficulty", minOf(35, difficulty)))
    private var baseNovelty by mutableIntStateOf(prefs.getInt(prefix+"baseNovelty", minOf(25, novelty)))
    val level get() = if (basic) baseDifficulty else difficulty
    val creativity get() = if (basic) baseNovelty else novelty
    val label get() = (if (basic) tr("基础模式") + " · " else "") +
        tr("难度") + " $level · " + tr("创新度") + " $creativity"
    fun toggle(value: Boolean) {
        basic = value
        prefs.edit().putBoolean("$id/basic", value).apply()
    }
    fun setLevel(value: Int) { if (basic) baseDifficulty = value else difficulty = value }
    fun setCreativity(value: Int) { if (basic) baseNovelty = value else novelty = value }
    fun save() {
        prefs.edit().putInt(prefix+"difficulty", difficulty).putInt(prefix+"novelty", novelty)
            .putInt(prefix+"baseDifficulty", baseDifficulty).putInt(prefix+"baseNovelty", baseNovelty).apply()
    }
}

@Composable
internal fun TargetControls(target: CourseTargets, enabled: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(target.basic, target::toggle, enabled = enabled)
        Text(tr("基础模式"), color = LocalOit.current.text)
    }
    Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        Column(Modifier.weight(1f)) {
            Dim(tr("难度") + "  " + target.level)
            Slider(target.level.toFloat(), { target.setLevel(it.roundToInt()) }, enabled = enabled,
                valueRange = 0f..(if (target.basic) 35f else 100f), onValueChangeFinished = target::save)
        }
        Column(Modifier.weight(1f)) {
            Dim(tr("创新度") + "  " + target.creativity)
            Slider(target.creativity.toFloat(), { target.setCreativity(it.roundToInt()) }, enabled = enabled,
                valueRange = 0f..(if (target.basic) 25f else 100f), onValueChangeFinished = target::save)
        }
    }
}
