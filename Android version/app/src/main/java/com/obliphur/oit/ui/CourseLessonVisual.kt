package com.obliphur.oit.ui

import android.graphics.Paint
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Slider
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.dp
import java.util.Locale
import kotlin.math.roundToInt

/** 仅使用本地公式和固定情境，图形不依赖教师输出。 */
@Composable
internal fun LessonVisual(courseId: String) {
    val title = when (courseId) {
        "oep" -> "二次函数与切线"
        "physics" -> "位移图与瞬时速度"
        "chemistry" -> "可逆反应的动态平衡"
        "biology" -> "血糖的负反馈调节"
        else -> return
    }
    var open by remember(courseId) { mutableStateOf(false) }
    PlainButton(if (open) "收起图解 · $title" else "交互图解 · $title") { open = !open }
    if (open) key(courseId) {
        OitCard {
            when (courseId) {
                "oep", "physics" -> SlopePlot(courseId == "physics")
                else -> MechanismFlow(courseId == "chemistry")
            }
        }
    }
}

private fun Float.reading() = String.format(Locale.US, "%.2f", if (kotlin.math.abs(this) < 0.0001f) 0f else this)

@Composable
private fun SlopePlot(motion: Boolean) {
    val colors = LocalOit.current
    val left = if (motion) 0f else -2f
    val height = if (motion) 24f else 12f
    var a by remember { mutableStateOf(if (motion) -1f else 1f) }
    var b by remember { mutableStateOf(if (motion) 2f else 0f) }
    var x by remember { mutableStateOf(left + 3f) }
    fun curve(t: Float) = if (motion) b * t + a * t * t / 2 else a * t * t + b
    val y = curve(x)
    val slope = if (motion) b + a * x else 2 * a * x
    Dim(if (motion) "恒加速度直线运动，初始位置为 0。s = v₀t + at²/2" else "f(x) = ax² + b；a = 0 时退化为常函数。")
    Canvas(Modifier.fillMaxWidth().height(210.dp)) {
        val x0 = 30.dp.toPx()
        val x1 = size.width - 34.dp.toPx()
        val pad = 16.dp.toPx()
        if (x1 <= x0) return@Canvas
        fun px(t: Float) = x0 + (t - left) * (x1 - x0) / 4
        fun py(v: Float) = center.y - v / height * (center.y - pad)
        val ink = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = colors.text.toArgb(); textSize = 11.dp.toPx(); textAlign = Paint.Align.CENTER
        }
        val canvas = drawContext.canvas.nativeCanvas
        for (i in 0..4) {
            val t = left + i
            drawLine(if (t == 0f) colors.dim else colors.border, Offset(px(t), pad), Offset(px(t), size.height - pad))
            canvas.drawText(t.toInt().toString(), px(t), size.height - 3.dp.toPx(), ink)
        }
        for (i in -3..3) {
            val v = height * i / 3
            drawLine(if (i == 0) colors.dim else colors.border, Offset(x0, py(v)), Offset(x1, py(v)))
            canvas.drawText(v.toInt().toString(), x0 / 2, py(v) + 4.dp.toPx(), ink)
        }
        canvas.drawText(if (motion) "s/m" else "y", px(0f), pad - 4.dp.toPx(), ink)
        canvas.drawText(if (motion) "t/s" else "x", x1 + 17.dp.toPx(), center.y + 4.dp.toPx(), ink)
        clipRect(x0, pad, x1, size.height - pad) {
            val path = Path().apply {
                moveTo(x0, py(curve(left)))
                for (i in 1..128) {
                    val t = left + i / 32f
                    lineTo(px(t), py(curve(t)))
                }
            }
            drawPath(path, colors.accent, style = Stroke(width = 2.5.dp.toPx()))
            drawLine(colors.danger, Offset(x0, py(y + slope * (left - x))),
                Offset(x1, py(y + slope * (left + 4 - x))), 1.5.dp.toPx())
        }
        drawCircle(colors.danger, 4.dp.toPx(), Offset(px(x), py(y)))
    }
    Dim(if (motion) "位移 ${y.reading()} m · 切线斜率 v = ${slope.reading()} m/s"
        else "f(x) = ${y.reading()} · 切线斜率 f′(x) = ${slope.reading()}", color = colors.text)
    Dim((if (motion) "加速度 a (m/s²)" else "系数 a") + " = ${a.reading()}")
    Slider(a, { a = (it * 2).roundToInt() / 2f }, valueRange = -2f..2f, steps = 7)
    Dim((if (motion) "初速度 v₀ (m/s)" else "截距 b") + " = ${b.reading()}")
    Slider(b, { b = (it * 2).roundToInt() / 2f }, valueRange = -2f..2f, steps = 7)
    Dim((if (motion) "时刻 t (s)" else "切点横坐标 x") + " = ${x.reading()}")
    Slider(x, { x = (it * 10).roundToInt() / 10f }, valueRange = left..(left + 4f), steps = 39)
}

@Composable
private fun MechanismFlow(chem: Boolean) {
    val colors = LocalOit.current
    val options = if (chem) listOf("加入 A", "加入 B", "不改变") else listOf("血糖偏高", "血糖偏低")
    val answers = if (chem) listOf("正向移动", "逆向移动", "不移动") else listOf("胰岛素", "胰高血糖素")
    var index by remember { mutableStateOf(0) }
    var guess by remember(index) { mutableStateOf(-1) }
    Dim(if (chem) "定温定容的理想体系 A ⇌ B，K = 2。初始平衡 [A] = 1、[B] = 2，浓度单位 mol/L。加入时浓度瞬增 1 mol/L。"
        else "健康人体短期调节的简化模型，只比较两种胰岛激素。")
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        options.forEachIndexed { i, s -> PlainButton(if (index == i) "✓ $s" else s) { index = i } }
    }
    Dim(if (chem) "预测：平衡如何移动？" else "预测：哪种激素分泌增加？", color = colors.text)
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        answers.forEachIndexed { i, s -> PlainButton(s) { guess = i } }
    }
    if (guess < 0) return
    Dim(if (guess == index) "预测正确" else "再想想：${answers[index]}", color = colors.accent)
    val nodes = if (chem) {
        val a = if (index == 0) 2 else 1
        val b = if (index == 1) 3 else 2
        val end = (a + b) / 3f
        listOf("瞬时反应商 Q = [B]/[A] = $b/$a ${listOf("<", ">", "=")[index]} K",
            listOf("正反应更快，A 减少、B 增多", "逆反应更快，B 减少、A 增多", "正逆反应速率仍相等")[index],
            "平衡 [A] ≈ ${end.reading()}， [B] ≈ ${(2 * end).reading()} mol/L",
            "Q = K，正逆反应等速，反应仍在进行")
    } else if (index == 0) listOf("血糖偏高", "胰岛 β 细胞：胰岛素分泌增加", "肌肉等摄取葡萄糖增加，糖原合成增强", "血糖回落 → 对 β 细胞的刺激减弱 ↺")
    else listOf("血糖偏低", "胰岛 α 细胞：胰高血糖素分泌增加", "肝糖原分解及糖异生增强，肝脏释放葡萄糖", "血糖回升 → 对 α 细胞的刺激减弱 ↺")
    nodes.forEachIndexed { i, text ->
        if (i > 0) Dim("  ↓", color = colors.accent)
        OitCard { Dim(text, color = colors.text) }
    }
    PlainButton("重新预测") { guess = -1 }
}
