package com.obliphur.oit.ui

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import com.obliphur.oit.core.CourseScore
import kotlin.math.roundToInt

private val ink = 0xff111827.toInt()
private val teal = 0xff365344.toInt()
private val paper = 0xfffffef9.toInt()

// 自绘谱号，避免依赖手机是否安装了音乐字体。
private fun Canvas.clef(bass: Boolean, top: Float, p: Paint) {
    save()
    translate(7f, top)
    p.color = ink
    p.style = Paint.Style.STROKE
    p.strokeWidth = 2.4f
    drawPath(Path().apply {
        if (bass) {
            moveTo(5f, 11f)
            cubicTo(-4f, -1f, 22f, -7f, 17f, 12f)
            quadTo(15f, 22f, 1f, 28f)
        } else {
            moveTo(9f, 29f)
            cubicTo(-2f, 20f, 21f, 14f, 19f, 27f)
            cubicTo(17f, 40f, -9f, 31f, 3f, 16f)
            cubicTo(8f, 10f, 20f, 1f, 12f, -12f)
            cubicTo(1f, -4f, 14f, 28f, 14f, 40f)
            quadTo(13f, 50f, 6f, 43f)
        }
    }, p)
    p.style = Paint.Style.FILL
    if (bass) {
        drawCircle(5f, 10f, 3.5f, p)
        for (y in listOf(4f, 12f)) drawCircle(23f, y, 1.8f, p)
    } else drawCircle(6f, 43f, 3f, p)
    restore()
}

@Composable
internal fun CourseStaff(score: CourseScore, first: Int, bars: Int, beat: Double,
                         description: String, modifier: Modifier) {
    Canvas(modifier.semantics { contentDescription = description }) {
        if (size.width <= 0f || size.height <= 0f) return@Canvas
        val c = drawContext.canvas.nativeCanvas
        val grand = score.clef == "grand"
        val height = if (grand) 178f else 98f
        val scale = minOf(size.height / height, size.width / (60 + bars * score.meter * 29))
        val width = size.width / scale
        val barWidth = (width - 56) / bars
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER }
        c.save()
        c.drawColor(0xffffffff.toInt())
        c.translate(0f, (size.height - scale * height) / 2)
        c.scale(scale, scale)
        val steps = intArrayOf(0,0,1,2,2,3,3,4,5,5,6,6)
        val flatPcs = setOf(3, 8, 10) // Eb, Ab, Bb
        val staves = if (grand) listOf(false, true) else listOf(score.clef == "bass")
        for (bass in staves) {
            val top = if (grand && bass) 112f else 32f
            c.clef(bass, top, p)
            p.textSize = 17f
            p.isFakeBoldText = true
            c.drawText(score.meter.toString(), 43f, top + 14, p)
            c.drawText("4", 43f, top + 30, p)
            p.isFakeBoldText = false
            p.strokeWidth = 0.8f
            for (i in 0..4) c.drawLine(2f, top + i * 8, width, top + i * 8, p)
            for (bar in 0 until bars) {
                val x0 = 56 + bar * barWidth
                val start = (first + bar) * score.meter
                p.color = ink
                p.strokeWidth = 1f
                c.drawLine(x0, top, x0, top + 32, p)
                c.drawLine(x0 + barWidth, top, x0 + barWidth, top + 32, p)
                if (bass == staves.first()) {
                    p.textSize = 10f
                    c.drawText((first + bar + 1).toString(), x0, 13f, p)
                }
                val accidentals = mutableSetOf<Int>()
                val notes = score.tones.filter { it.bass == bass && it.beat >= start && it.beat < start + score.meter }
                // 休止符绘制（全/二/四/八分）
                var cursor = start.toDouble()
                fun rest(until: Double) {
                    val length = until - cursor
                    if (length < 0.5) return
                    val x = x0 + ((cursor - start + length / 2) * barWidth / score.meter).toFloat()
                    p.color = ink
                    when {
                        length >= score.meter -> c.drawRect(x - 5, top + 8, x + 5, top + 12, p)
                        length >= 2.0 -> c.drawRect(x - 5, top + 12, x + 5, top + 16, p)
                        length >= 1.0 -> {
                            p.textSize = 18f
                            c.drawText("𝄽", x, top + 24, p)
                        }
                        else -> {
                            p.textSize = 15f
                            c.drawText("𝄾", x, top + 22, p)
                        }
                    }
                }
                for (n in notes) {
                    rest(n.beat)
                    cursor = maxOf(cursor, n.beat + n.length)
                    val x = x0 + 15 + ((n.beat - start) * (barWidth - 16) / score.meter).toFloat()
                    val step = n.pitch / 12 * 7 + steps[n.pitch % 12]
                    val y = top + 4f * ((if (bass) 33 else 45) - step)
                    p.color = if (n.beat == beat) teal else ink
                    if (n.beat == beat) {
                        p.color = 0x4534cab0
                        c.drawRoundRect(x-9, top-12, x+9, top+44, 4f, 4f, p)
                        p.color = teal
                    }
                    for (line in -4..8) if ((line < 0 && y <= top + line*8) || (line > 4 && y >= top + line*8))
                        c.drawLine(x-8, top+line*8, x+8, top+line*8, p)
                    p.textSize = 13f
                    if (score.black(n.pitch)) {
                        val isFlat = (n.pitch % 12) in flatPcs
                        if (accidentals.add(step)) c.drawText(if (isFlat) "♭" else "♯", x-10, y+4, p)
                    } else if (accidentals.remove(step)) c.drawText("♮", x-10, y+4, p)
                    c.save()
                    c.rotate(-20f, x, y)
                    c.drawOval(x-5, y-3.5f, x+5, y+3.5f, p)
                    if (n.length >= 2) {
                        val color = p.color
                        p.color = paper
                        c.drawOval(x-3.5f, y-2, x+3.5f, y+2, p)
                        p.color = color
                    }
                    c.restore()
                    if (n.length < 4) {
                        val dir = if (y >= top + 16) 1f else -1f
                        val sx = x + dir * 4.5f
                        val sy = y - dir * 23
                        c.drawLine(sx, y, sx, sy, p)
                        if (n.length < 1) c.drawPath(Path().apply {
                            moveTo(sx, sy)
                            quadTo(sx+10, sy+dir*8, sx+6, sy+dir*15)
                            quadTo(sx+7, sy+dir*9, sx, sy+dir*5)
                        }, p)
                    }
                    if (n.length == 1.5 || n.length == 3.0 || n.length == 0.75) c.drawCircle(x+8, y-2, 1.6f, p)
                    p.textSize = 10f
                    if (n.finger > 0) c.drawText(n.finger.toString(), x, if (bass) top+60 else top-17, p)
                }
                rest((start + score.meter).toDouble())
            }
        }
        c.restore()
    }
}

@Composable
internal fun CourseKeyboard(whites: List<Int>, held: Set<Int>, key: (Int, Boolean) -> Unit, modifier: Modifier) {
    Canvas(modifier.pointerInput(whites, key) {
        val active = mutableSetOf<Int>()
        try {
            awaitPointerEventScope {
                while (true) {
                    val pressed = awaitPointerEvent().changes.filter { it.pressed }.mapNotNull { change ->
                        change.consume()
                        val x = change.position.x * whites.size / size.width
                        val y = change.position.y / size.height
                        val edge = x.roundToInt()
                        if (x < 0 || x >= whites.size || y !in 0f..1f) null
                        else if (y < .61f && edge in 1 until whites.size && kotlin.math.abs(x-edge) < .30f &&
                            whites[edge] - whites[edge-1] == 2) whites[edge]-1
                        else whites[x.toInt()]
                    }.toSet()
                    (active - pressed).forEach { key(it, false) }
                    (pressed - active).forEach { key(it, true) }
                    active.clear()
                    active.addAll(pressed)
                }
            }
        } finally { active.forEach { key(it, false) } }
    }) {
        val c = drawContext.canvas.nativeCanvas
        if (whites.isEmpty() || size.width <= 0f || size.height <= 0f) return@Canvas
        val w = size.width / whites.size
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER; textSize = minOf(w*.5f, size.height*.24f) }
        c.drawColor(0xff94a398.toInt())
        whites.forEachIndexed { i, pitch ->
            p.color = if (pitch in held) 0xffb6ccae.toInt() else paper
            c.drawRect(i*w+1, 0f, (i+1)*w-1, size.height, p)
            if (pitch % 12 == 0) {
                p.color = ink
                c.drawText("C" + (pitch/12-1), (i+.5f)*w, size.height*.93f, p)
            }
        }
        whites.forEachIndexed { i, pitch ->
            if (i > 0 && pitch - whites[i-1] == 2) {
                p.color = if (pitch-1 in held) 0xff829384.toInt() else 0xff243d33.toInt()
                c.drawRect((i-.3f)*w, 0f, (i+.3f)*w, size.height*.61f, p)
            }
        }
    }
}
