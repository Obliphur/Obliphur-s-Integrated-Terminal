package com.obliphur.oit.ui

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.core.CourseDefinition
import com.obliphur.oit.core.tr

// 与桌面 course_web/styles.py 保持一致，仅覆盖课程工作区。
@Composable
internal fun CourseTheme(content: @Composable () -> Unit) {
    val colors = LocalOit.current.copy(
        dark = false, bg = Color(0xfff5f4ed), card = Color(0xfffffef9), accent = Color(0xff365344),
        text = Color(0xff1f302b), dim = Color(0xff526459), strong = Color(0xff243d33),
        success = Color(0xff294c34), warn = Color(0xff72531c), border = Color(0xffd8ded0),
        danger = Color(0xff882d21), dangerBg = Color(0xfff8e4dc), onAccent = Color(0xfffffdf3))
    CompositionLocalProvider(LocalOit provides colors, LocalContentColor provides colors.text) {
        MaterialTheme(colorScheme = lightColorScheme(
            primary = colors.accent, onPrimary = colors.onAccent, secondary = colors.strong,
            primaryContainer = Color(0xffe3eadc), onPrimaryContainer = colors.strong,
            secondaryContainer = Color(0xffe3eadc), onSecondaryContainer = colors.strong,
            background = colors.bg, onBackground = colors.text, surface = colors.card,
            surfaceContainerHigh = colors.card, surfaceVariant = Color(0xfff7f7f1),
            onSurface = colors.text, onSurfaceVariant = colors.dim, outline = Color(0xff829384),
            outlineVariant = colors.border, error = colors.danger, errorContainer = colors.dangerBg),
            shapes = Shapes(small = RoundedCornerShape(6.dp), medium = RoundedCornerShape(10.dp),
                large = RoundedCornerShape(10.dp), extraLarge = RoundedCornerShape(12.dp))) {
            ProvideTextStyle(MaterialTheme.typography.bodyMedium) {
                Box(Modifier.fillMaxSize().background(colors.bg)) { content() }
            }
        }
    }
}

@Composable
private fun SideItem(code: String, title: String, selected: Boolean, click: () -> Unit) {
    val o = LocalOit.current
    Row(Modifier.fillMaxWidth().background(if (selected) o.accent.copy(alpha = 0.14f) else Color.Transparent,
        RoundedCornerShape(6.dp)).clickable(onClick = click).padding(horizontal = 10.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically) {
        if (code.isNotEmpty()) Text(code, Modifier.widthIn(min = 40.dp), fontSize = 11.sp, color = o.dim, fontWeight = FontWeight.Bold)
        Text(title, color = if (selected) o.strong else o.text, fontSize = 14.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal)
    }
}

@Composable
internal fun CourseWorkspace(scroll: ScrollState, section: String, course: CourseDefinition,
                             enabled: List<CourseDefinition>, badge: String, navigate: (String) -> Unit,
                             open: (String) -> Unit,
                             overlay: @Composable BoxScope.() -> Unit = {},
                             content: @Composable ColumnScope.() -> Unit) {
    val o = LocalOit.current
    var expanded by rememberSaveable { mutableStateOf(false) }
    val links = listOf(
        "report" to tr("学习报告"),
        "style" to tr("教师风格"),
        "models" to tr("模型配置"),
        "modules" to tr("课程管理"))
    var settingsOpen by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(section) {
        if (links.drop(1).any { it.first == section }) settingsOpen = true
    }
    val page = links.firstOrNull { it.first == section }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 700.dp
        val sidebar: @Composable ColumnScope.() -> Unit = {
            Dim(tr("课程目录"), Modifier.padding(8.dp), size = 13)
            enabled.forEach {
                SideItem(it.shortLabel, it.name, page == null && it.id == course.id) {
                    expanded = false
                    open(it.id)
                }
            }
            HorizontalDivider(Modifier.padding(vertical = 6.dp), color = o.border)
            SideItem("", links.first().second, section == "report") { expanded = false; navigate("report") }
            SideItem("", tr("课程设置") + (if (settingsOpen) " ▾" else " ▸"), false) { settingsOpen = !settingsOpen }
            if (settingsOpen) links.drop(1).forEach { (id, title) ->
                SideItem("", "　$title", id == section) { expanded = false; navigate(id) }
            }
        }
        Column(Modifier.fillMaxSize()) {
            CourseHeader(badge)
            Row(Modifier.weight(1f).widthIn(max = 1120.dp).fillMaxWidth().align(Alignment.CenterHorizontally)) {
                if (wide) Column(Modifier.width(202.dp).verticalScroll(rememberScrollState())
                    .padding(start = 14.dp, top = 10.dp, bottom = 12.dp), content = sidebar)
                Column(Modifier.weight(1f).fillMaxHeight()) {
                    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        if (!wide) Box {
                            Text("☰  " + tr("目录"), color = o.accent, modifier = Modifier.clickable { expanded = true }
                                .padding(vertical = 9.dp, horizontal = 6.dp))
                            DropdownMenu(expanded, { expanded = false }, Modifier.width(232.dp), content = sidebar)
                        }
                        Text(page?.second ?: course.name, Modifier.weight(1f).padding(start = 8.dp),
                            color = o.text, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                    }
                    HorizontalDivider(Modifier.padding(horizontal = 14.dp), color = o.border)
                    Box(Modifier.weight(1f).fillMaxWidth()) {
                        Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(14.dp),
                            verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
                        overlay()
                    }
                }
            }
        }
    }
}


@Composable
internal fun CourseHeader(badge: String) {
    val o = LocalOit.current
    Row(Modifier.fillMaxWidth().background(o.strong).padding(horizontal = 16.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text("OIT", color = o.onAccent, fontWeight = FontWeight.ExtraBold, letterSpacing = 1.sp)
        Text("   /   ", color = Color(0xffb6ccae))
        Text(tr("长期课程"), Modifier.weight(1f), color = o.onAccent, maxLines = 1,
            overflow = TextOverflow.Ellipsis)
        Text(badge, Modifier.background(o.onAccent, RoundedCornerShape(24.dp))
            .padding(horizontal = 10.dp, vertical = 3.dp), color = o.strong, fontSize = 12.sp)
    }
}

@Composable
internal fun CourseSteps(count: Int, index: Int) {
    val o = LocalOit.current
    val scroll = rememberScrollState()
    val density = androidx.compose.ui.platform.LocalDensity.current
    LaunchedEffect(index) {
        scroll.scrollTo(with(density) { ((index - 2).coerceAtLeast(0) * 46).dp.roundToPx() })
    }
    Row(Modifier.fillMaxWidth().horizontalScroll(scroll), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        repeat(count) { i ->
            val fill = when {
                i == index -> Color(0xffe3eadc)
                i < index -> Color(0xffdcebdd)
                else -> Color(0xfff7f7f1)
            }
            val shape = RoundedCornerShape(5.dp)
            Box(Modifier.width(40.dp).background(fill, shape)
                .border(1.dp, if (i == index) o.accent else o.border, shape).padding(vertical = 4.dp),
                contentAlignment = Alignment.Center) {
                Text((i+1).toString(), color = if (i == index) o.strong else o.dim, fontSize = 12.sp,
                    fontWeight = if (i == index) FontWeight.Bold else FontWeight.Normal)
            }
        }
    }
}
