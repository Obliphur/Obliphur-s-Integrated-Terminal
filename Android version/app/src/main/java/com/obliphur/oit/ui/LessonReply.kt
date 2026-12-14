package com.obliphur.oit.ui

import android.graphics.Paint
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject
import kotlin.math.abs

private data class PlotPoint(val label: String, val x: Double, val y: Double, val value: String)
private data class LessonPlot(val type: String, val title: String, val axes: String, val points: List<PlotPoint>)

private fun parsePlot(source: String): LessonPlot? = runCatching {
    require(source.length <= 12000)
    val data = JSONObject(source)
    val type = data.getString("type")
    require(type in setOf("line", "bar", "scatter"))
    fun label(value: Any): String {
        require(value is String && value.length <= 120 && value.none { it.code < 32 })
        return value
    }
    fun number(value: Any) = (value as Number).toDouble().also { require(abs(it) <= 1e100) }
    val rows = data.getJSONArray("points")
    require(rows.length() in 1..80 && (type != "line" || rows.length() >= 2))
    val points = List(rows.length()) { i ->
        val pair = rows.getJSONArray(i)
        require(pair.length() == 2)
        val a = pair.get(0)
        val b = pair.get(1)
        if (type == "bar" && a is String) label(a) else number(a)
        PlotPoint(a.toString(), if (type == "bar") i.toDouble() else number(a), number(b), b.toString())
    }
    val axes = label(data.opt("x") ?: "x") + " · " + label(data.opt("y") ?: "y")
    LessonPlot(type, label(data.opt("title") ?: ""), axes, points)
}.getOrNull()

private val fences = Regex("```([\\s\\S]*?)```")

@Composable
internal fun LessonReply(reply: String) {
    val palette = LocalOit.current
    val blocks = remember(reply) {
        val parts = mutableListOf<Pair<String, LessonPlot?>>()
        var start = 0
        for (match in fences.findAll(reply)) {
            val code = match.groupValues[1]
            if (code.substringBefore('\n').trimEnd() != "oit-chart") continue
            val chart = parsePlot(code.substringAfter('\n')) ?: continue
            parts.add(reply.substring(start, match.range.first).trimEnd('\r', '\n') to chart)
            start = match.range.last + 1
        }
        parts.add(reply.substring(start).trimStart('\r', '\n') to null)
        parts
    }
    for ((body, chart) in blocks) {
        if (body.isNotEmpty()) Text(body, color = palette.text, fontSize = 15.sp, lineHeight = 23.sp)
        if (chart != null) PlotCard(chart)
    }
}

@Composable
private fun PlotCard(chart: LessonPlot) {
    val palette = LocalOit.current
    val p = chart.points
    val bar = chart.type == "bar"
    val ys = p.map { it.y } + if (bar) listOf(0.0) else emptyList()
    val lo = ys.min()
    val hi = ys.max()
    val left = p.minOf { it.x }
    val right = p.maxOf { it.x }
    var open by remember(chart) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
        if (chart.title.isNotEmpty()) Text(chart.title, color = palette.text)
        Canvas(Modifier.fillMaxWidth().height(190.dp)) {
            val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = palette.dim.toArgb()
                textSize = 11.dp.toPx()
                textAlign = Paint.Align.RIGHT
            }
            val margin = minOf(76.dp.toPx(), size.width * .32f)
            val w = (size.width - margin - 8.dp.toPx()).coerceAtLeast(1f)
            val h = size.height - 32.dp.toPx()
            val top = 10.dp.toPx()
            fun y(v: Double) = top + h * (if (lo == hi) .5f else ((hi-v)/(hi-lo)).toFloat())
            fun x(i: Int) = margin + w * when {
                bar -> (i + .5f) / p.size
                left == right -> .5f
                else -> ((p[i].x-left)/(right-left)).toFloat()
            }
            val canvas = drawContext.canvas.nativeCanvas
            for (i in 0..4) {
                if (lo == hi && i != 2) continue
                val value = lo + (hi-lo)*i/4
                val py = y(value)
                drawLine(palette.dim.copy(alpha = .2f), Offset(margin, py), Offset(margin+w, py))
                canvas.drawText("%.4g".format(value), margin-4.dp.toPx(), py+4.dp.toPx(), paint)
            }
            if (bar) drawLine(palette.dim, Offset(margin,y(0.0)), Offset(margin+w,y(0.0)))
            p.forEachIndexed { i, point ->
                val pos = Offset(x(i), y(point.y))
                if (bar) {
                    val bw = minOf(40.dp.toPx(), w*.7f/p.size)
                    val base = y(0.0)
                    drawRect(if (point.y < 0) Color(0xffc16a49) else palette.accent,
                        Offset(pos.x-bw/2, minOf(base,pos.y)), Size(bw,abs(base-pos.y)))
                } else {
                    if (i > 0 && chart.type == "line")
                        drawLine(palette.accent, Offset(x(i-1),y(p[i-1].y)),pos,2.dp.toPx())
                    drawCircle(palette.accent, 3.dp.toPx(), pos)
                }
            }
            paint.textAlign = Paint.Align.LEFT
            canvas.drawText(if (bar) p.first().label.take(8) else "%.4g".format(left), margin, size.height-2.dp.toPx(), paint)
            if (left != right) {
                paint.textAlign = Paint.Align.RIGHT
                canvas.drawText(if (bar) p.last().label.take(8) else "%.4g".format(right), margin+w, size.height-2.dp.toPx(), paint)
            }
        }
        Text((if (open) "▾ " else "▸ ") + chart.axes, color = palette.accent,
            modifier = Modifier.fillMaxWidth().clickable { open = !open }.padding(vertical = 10.dp))
        if (open) p.forEach { point ->
            Row(Modifier.fillMaxWidth()) {
                Text(point.label, Modifier.weight(1f), color = palette.dim)
                Text(point.value, Modifier.weight(1f), color = palette.text)
            }
        }
    }
}
