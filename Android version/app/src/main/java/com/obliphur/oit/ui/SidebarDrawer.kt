package com.obliphur.oit.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInParent
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.zIndex
import com.obliphur.oit.core.SidebarOrder
import com.obliphur.oit.core.tr
import kotlin.math.roundToInt

/**
 * Draggable navigation list with a movable divider line.
 * Items placed below the divider are visually dimmed (unless currently selected),
 * matching desktop `app/app_sidebar.py`.
 */
@Composable
fun SidebarNavList(
    pages: List<Pair<String, String>>,
    order: List<String>,
    currentPage: String,
    cp: ContractColors?,
    sideBg: Color,
    navLabel: (String, String) -> String,
    onSelect: (String) -> Unit,
    onReorder: (List<String>) -> Unit,
    onDragStateChanged: (Boolean) -> Unit,
    modifier: Modifier = Modifier,
) {
    val o = LocalOit.current
    val haptic = LocalHapticFeedback.current
    val pageMap = remember(pages) { pages.toMap() }
    val visibleOrder = remember(order, pageMap) {
        order.filter { it == SidebarOrder.DIVIDER || it in pageMap }
    }

    var dragKey by remember { mutableStateOf<String?>(null) }
    var dragOffsetY by remember { mutableFloatStateOf(0f) }
    var dropBefore by remember { mutableStateOf<String?>(null) }
    val itemBounds = remember { mutableStateMapOf<String, Pair<Float, Float>>() }
    val scrollState = rememberScrollState()

    val currentOrder by rememberUpdatedState(order)
    val currentVisible by rememberUpdatedState(visibleOrder)
    val currentDropBefore by rememberUpdatedState(dropBefore)
    val currentOnReorder by rememberUpdatedState(onReorder)
    val currentOnDragStateChanged by rememberUpdatedState(onDragStateChanged)

    fun calcDropBefore(key: String, pointerY: Float): String? {
        val others = currentVisible.filter { it != key }
        for (other in others) {
            val (top, height) = itemBounds[other] ?: continue
            if (pointerY < top + height / 2f) return other
        }
        return null
    }

    val dividerColor = cp?.line ?: o.dim
    val indicatorColor = cp?.line ?: o.accent

    Box(modifier.verticalScroll(scrollState, enabled = dragKey == null)) {
        Column(Modifier.fillMaxWidth()) {
            for (key in visibleOrder) {
                val isDragging = dragKey == key
                val isDivider = key == SidebarOrder.DIVIDER
                val dragMod = Modifier
                    .zIndex(if (isDragging) 1f else 0f)
                    .onGloballyPositioned { coords ->
                        itemBounds[key] = coords.positionInParent().y to coords.size.height.toFloat()
                    }
                    .graphicsLayer {
                        if (isDragging) {
                            translationY = dragOffsetY
                            alpha = 0.85f
                        }
                    }
                    .pointerInput(key) {
                        var pointerY = 0f
                        detectDragGesturesAfterLongPress(
                            onDragStart = { offset ->
                                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                dragKey = key
                                dragOffsetY = 0f
                                pointerY = (itemBounds[key]?.first ?: 0f) + offset.y
                                dropBefore = calcDropBefore(key, pointerY)
                                currentOnDragStateChanged(true)
                            },
                            onDrag = { change, dragAmount ->
                                change.consume()
                                dragOffsetY += dragAmount.y
                                pointerY += dragAmount.y
                                dropBefore = calcDropBefore(key, pointerY)
                            },
                            onDragEnd = {
                                val next = SidebarOrder.move(currentOrder, key, currentDropBefore)
                                dragKey = null
                                dragOffsetY = 0f
                                dropBefore = null
                                currentOnDragStateChanged(false)
                                if (next != currentOrder) currentOnReorder(next)
                            },
                            onDragCancel = {
                                dragKey = null
                                dragOffsetY = 0f
                                dropBefore = null
                                currentOnDragStateChanged(false)
                            },
                        )
                    }

                if (isDivider) {
                    val sereneDiv = cp == null && o.isSerene
                    Box(
                        dragMod
                            .fillMaxWidth()
                            .height(if (sereneDiv) 20.dp else 28.dp)
                            .background(sideBg)
                            .then(if (isDragging) Modifier.border(1.dp, indicatorColor) else Modifier),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (!sereneDiv) {
                            Box(
                                Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp)
                                    .height(2.dp)
                                    .background(dividerColor),
                            )
                        }
                    }
                } else {
                    val label = pageMap[key] ?: continue
                    val on = key == currentPage ||
                        (key == "settings" && (currentPage == "ach" || currentPage == "reset")) ||
                        (key == "stats" && currentPage == "cal")
                    val dimmed = SidebarOrder.isDimmed(order, key)
                    val baseFg = if (cp != null) cp.sideText else o.text
                    val normalFg = if (dimmed) lerp(sideBg, baseFg, 0.45f) else baseFg
                    val textColor = if (on) (cp?.startText ?: o.accent) else normalFg
                    val path = if (cp == null && o.isSerene) navPaths[key] else null
                    val itemBg = when {
                        cp != null && on -> cp.sideOn
                        path != null && on -> o.wash(0.11f)
                        else -> sideBg
                    }
                    val itemShape = androidx.compose.foundation.shape.RoundedCornerShape(OitRadii.sm)

                    // 指令标记: 持有合约 / 统计任务时, 在对应入口上盖一朵几乎看不见的花
                    Box(
                        dragMod
                            .fillMaxWidth()
                            .then(if (path != null) Modifier.padding(horizontal = 8.dp, vertical = 2.dp) else Modifier)
                            .background(itemBg, if (path != null) itemShape else androidx.compose.ui.graphics.RectangleShape)
                            .then(if (isDragging) Modifier.border(1.dp, indicatorColor) else Modifier)
                            .clickable(enabled = dragKey == null) { onSelect(key) },
                        contentAlignment = Alignment.CenterStart,
                    ) {
                        if (path != null && on) {
                            Box(
                                Modifier
                                    .padding(start = 2.dp)
                                    .size(width = 3.dp, height = 18.dp)
                                    .background(o.accent, androidx.compose.foundation.shape.RoundedCornerShape(999.dp))
                            )
                        }
                        if (path != null) {
                            val icon = remember(path) { PathParser().parsePathString(path).toPath() }
                            Canvas(Modifier.padding(start = 16.dp).size(19.dp)) {
                                scale(size.width / 24f, pivot = Offset.Zero) {
                                    drawPath(icon, textColor, style = Stroke(1.75f, cap = StrokeCap.Round, join = StrokeJoin.Round))
                                }
                            }
                        }
                        Text(
                            navLabel(key, tr(label)).let { if (path == null) it else it.substringAfter("  ").trim() },
                            color = textColor,
                            fontSize = if (path != null) 15.sp else 16.sp,
                            fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(start = if (path == null) 24.dp else 46.dp, end = 20.dp, top = if (path != null) 12.dp else 14.dp, bottom = if (path != null) 12.dp else 14.dp),
                        )
                        if ((key == "contract" && prescriptMark("contract")) || (key == "stats" && prescriptMark("stats"))) {
                            PrescriptMark(Modifier.align(Alignment.CenterEnd).padding(end = 24.dp))
                        }
                    }
                }
            }
        }

        if (dragKey != null) {
            val others = visibleOrder.filter { it != dragKey }
            val indicatorY = if (dropBefore != null) {
                itemBounds[dropBefore]?.first ?: 0f
            } else {
                others.lastOrNull()?.let { k -> itemBounds[k]?.let { (t, h) -> t + h } } ?: 0f
            }
            Box(
                Modifier
                    .fillMaxWidth()
                    .offset { IntOffset(0, indicatorY.roundToInt()) }
                    .padding(horizontal = 8.dp)
                    .height(2.dp)
                    .background(indicatorColor)
                    .zIndex(2f),
            )
        }
    }
}

// 与桌面侧栏共用 24 × 24 视口。
private val navPaths = mapOf(
    "timer" to "M9 2H15 M12 2V5 M19 6L17.5 7.5 M20 13A8 8 0 1 1 4 13A8 8 0 1 1 20 13 M12 13L15 10",
    "net" to "M2 9Q12 0 22 9 M5 12Q12 5.5 19 12 M8 15Q12 11 16 15 M12 18V19",
    "log" to "M6 4H18Q20 4 20 6V19Q20 21 18 21H6Q4 21 4 19V6Q4 4 6 4 M8 2V6 M16 2V6 M8 11H16 M8 15H13",
    "cal" to "M4 6H20Q21 6 21 7V19Q21 20 20 20H4Q3 20 3 19V7Q3 6 4 6 M8 3V7 M16 3V7 M3 10H21 M8 14H8.01 M12 14H12.01 M16 14H16.01",
    "stats" to "M4 3V20H21 M9 16V11 M14 16V5 M19 16V8",
    "course" to "M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20",
    "comm" to "M7 18L3 21V7Q3 4 6 4H18Q21 4 21 7V15Q21 18 18 18H7 M8 9H16 M8 13H13",
    "settings" to "M3 7H6 M10 7H21 M3 17H14 M18 17H21 M10 7A2 2 0 1 1 6 7A2 2 0 1 1 10 7 M18 17A2 2 0 1 1 14 17A2 2 0 1 1 18 17",
    "contract" to "M5 3H15L19 7V21H5Z M14 3V8H19 M9 14L11 16L15 12",
    "prescript" to "M6 3H19V17Q19 21 15 21H6Q3 21 3 17H14Q14 21 16 21 M6 17V3 M10 8H15 M10 12H14",
    "ach" to "M8 4H16V9A4 4 0 0 1 8 9Z M8 6H5A2 2 0 0 0 7 10 M16 6H19A2 2 0 0 1 17 10 M12 13V17 M8 20H16 M9.5 17H14.5",
    "reset" to "M3 12A9 9 0 1 0 6 5.3L3 8 M3 3V8H8",
    "room" to "M4 10.5L12 4L20 10.5V19A1 1 0 0 1 19 20H5A1 1 0 0 1 4 19Z M9.5 20V14H14.5V20",
)
