package com.obliphur.oit.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.State
import androidx.compose.material3.ProvideTextStyle
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.graphics.lerp

/** 静谧全局四级圆角（6 / 10 / 16 / 24dp）。 */
internal object OitRadii {
    val xs = 6.dp
    val sm = 10.dp
    val md = 16.dp
    val lg = 24.dp
}

/** 静谧全局 4dp 基准间距。 */
internal object OitSpacing {
    val xxs = 4.dp
    val xs = 8.dp
    val sm = 12.dp
    val md = 16.dp
    val lg = 20.dp
    val xl = 24.dp
    val xxl = 32.dp
}

/** 一整套颜色 (同桌面版 config.THEMES). 程序各处只从这里取色. */
data class OitColors(
    val dark: Boolean,
    val bg: Color, val card: Color, val accent: Color, val text: Color, val dim: Color, val strong: Color,
    val success: Color, val warn: Color, val border: Color, val danger: Color, val dangerBg: Color,
    val onAccent: Color, val chartOther: Color, val chartEmpty: Color, val chartFuture: Color,
    val focusStudy: Color, val focusBreak: Color, val chart: List<Color>,
)

/** 是否处于静谧系列主题（都市之意等特殊主题保持原风格）。 */
internal val OitColors.isSerene: Boolean
    get() = this === THEMES["serene"] || this === THEMES["serene_dark"]

internal fun OitColors.wash(alpha: Float = 0.09f): Color = lerp(card, accent, alpha)
internal fun OitColors.hairline(): Color = if (isSerene) lerp(card, border, 0.72f) else border
internal fun OitColors.edge(): Color = if (isSerene) lerp(border, accent, 0.22f) else border
internal val OitColors.gold: Color
    get() = if (dark) Color(0xFFCFAD7C) else Color(0xFFAC8958)

/** 计时界面状态环境色（低饱和度，仅用于静谧主题的隐约渐变与呼吸点）。 */
internal fun OitColors.ambientColor(phase: String): Color {
    if (!isSerene) return accent
    return when (phase) {
        "study" -> if (dark) Color(0xFF8AA8D6) else Color(0xFF5D7EB0)       // 雾蓝
        "break" -> if (dark) Color(0xFF8EC2A6) else Color(0xFF5B8C72)       // 鼠尾草绿
        "free" -> if (dark) Color(0xFFB5A4D8) else Color(0xFF7D6CA3)        // 淡紫
        "idle", "wait" -> if (dark) Color(0xFF909AA8) else Color(0xFF8D98A6) // 银灰
        "warn" -> if (dark) Color(0xFFD9B06E) else Color(0xFFB88437)        // 琥珀
        "over", "timeout" -> if (dark) Color(0xFFD68890) else Color(0xFF9A444C) // 暗红
        else -> accent
    }
}

/** 沟通人设极轻微的印象色（仅用于头像外环、名称与局部装饰）。 */
internal fun OitColors.personaColor(who: String): Color {
    if (!isSerene) return accent
    val key = who.lowercase()
    return when {
        "charlotte" in key || "夏洛特" in who -> if (dark) Color(0xFF97B3DC) else Color(0xFF6B8BB8)
        "claudia" in key || "克劳迪娅" in who -> gold
        "gemina" in key || "吉米娜" in who || "哈基米" in who -> if (dark) Color(0xFFB4A0D6) else Color(0xFF8A76AE)
        else -> edge()
    }
}

/** 学科色仅用于静谧主题的章节、题签和评估图。 */
internal fun OitColors.subjectColor(id: String): Color {
    if (this !== THEMES["serene"] && this !== THEMES["serene_dark"]) return accent
    return when (id) {
        "oep" -> if (dark) Color(0xFF99C7EF) else Color(0xFF315D84)
        "physics" -> if (dark) Color(0xFFB5BAFF) else Color(0xFF5057A0)
        "chemistry" -> if (dark) Color(0xFF7DD2CB) else Color(0xFF146D70)
        "biology" -> if (dark) Color(0xFF91D4A7) else Color(0xFF386D4C)
        "chinese", "literature" -> if (dark) Color(0xFFF1A6BA) else Color(0xFF913F55)
        "english", "gaokao_english" -> if (dark) Color(0xFFEFBF88) else Color(0xFF895320)
        "music" -> if (dark) Color(0xFFD1AFEA) else Color(0xFF70538D)
        else -> accent
    }
}

private fun c(hex: String) = Color(android.graphics.Color.parseColor(hex))

val THEMES = mapOf(
    "serene" to OitColors(false,
        c("#F6F7F9"), c("#FFFFFF"), c("#526DA5"), c("#252B36"), c("#626D80"), c("#192231"),
        c("#35735F"), c("#946217"), c("#E4E8EF"), c("#B9404B"), c("#FCECEF"),
        c("#FFFFFF"), c("#94A1B5"), c("#E4E8EF"), c("#EDF0F5"), c("#526DA5"), c("#45846D"),
        listOf("#526DA5", "#45846D", "#AC8958", "#BB5964", "#8871AF", "#388392", "#AF638B", "#738742", "#BD7146").map(::c)),
    "serene_dark" to OitColors(true,
        c("#171A20"), c("#20242C"), c("#91ACE3"), c("#E5E9F0"), c("#9BA6B8"), c("#F6F8FC"),
        c("#82CAB1"), c("#E0B572"), c("#303743"), c("#FF929C"), c("#412931"),
        c("#151D2E"), c("#67748B"), c("#303743"), c("#252B35"), c("#91ACE3"), c("#82CAB1"),
        listOf("#91ACE3", "#82CAB1", "#CFAD7C", "#EF8C9B", "#B39CDF", "#70BFCB", "#D897C1", "#B2C986", "#E6A172").map(::c)),
    "classic" to OitColors(false,
        c("#ffffff"), c("#f8f9fa"), c("#2563eb"), c("#1e293b"), c("#64748b"), c("#0f172a"),
        c("#16a34a"), c("#d97706"), c("#e2e8f0"), c("#dc2626"), c("#fef2f2"),
        c("#ffffff"), c("#94a3b8"), c("#e2e8f0"), c("#f1f5f9"), c("#2563eb"), c("#16a34a"),
        listOf("#2563eb", "#16a34a", "#d97706", "#dc2626", "#7c3aed", "#0891b2", "#db2777", "#65a30d", "#ea580c").map(::c)),
    // 参考 Claude 的浅色界面: 通体米白, 卡片只靠细描边区分, 陶土橙强调色
    "claude" to OitColors(false,
        c("#faf9f5"), c("#faf9f5"), c("#c96442"), c("#141413"), c("#73726c"), c("#141413"),
        c("#5b7f4a"), c("#b8741a"), c("#e6e3d8"), c("#b5412f"), c("#f8ebe5"),
        c("#ffffff"), c("#b3b0a6"), c("#e6e3d9"), c("#f4f2eb"), c("#c96442"), c("#788c5d"),
        listOf("#c96442", "#6a9bcc", "#788c5d", "#d4a27f", "#9b7bb8", "#4a8f86", "#b5577a", "#a68a3e", "#5e6b8a").map(::c)),
    // 参考 Claude 的深色界面: 炭灰底色, 亮一点的陶土橙
    "claude_dark" to OitColors(true,
        c("#262624"), c("#30302e"), c("#d97757"), c("#f5f4ee"), c("#a3a199"), c("#ffffff"),
        c("#8fb47a"), c("#e0a458"), c("#43423d"), c("#e5705e"), c("#3a2925"),
        c("#ffffff"), c("#77756e"), c("#3d3c38"), c("#2d2d2b"), c("#d97757"), c("#8fa673"),
        listOf("#d97757", "#7eaedb", "#8fa673", "#ddb28f", "#ad8fca", "#5fa89e", "#cc6f91", "#c2a457", "#8090b5").map(::c)),
    // 都市之意 (同桌面版 themes/urban_will): 全黑底色, 不画卡片边框; 独占「指令」页
    "urban_will" to OitColors(true,
        c("#000000"), c("#000000"), c("#a5f3ff"), c("#e8f7f6"), c("#6f8f8c"), c("#ffffff"),
        c("#7ee0b8"), c("#e7c082"), c("#0b1b1d"), c("#ff5c72"), c("#000000"),
        c("#000000"), c("#3f5b5a"), c("#0a1414"), c("#050909"), c("#a5f3ff"), c("#7ee0b8"),
        listOf("#a5f3ff", "#7ee0b8", "#e7c082", "#ff7a8c", "#8fa8ff", "#63d4d4", "#d39cff", "#b7e36b", "#ffa45c").map(::c)),
)

val LocalOit = staticCompositionLocalOf { THEMES["serene"]!! }
/** 重画信号 (每秒 + 状态每次变化): 读 `LocalTick.current.value` 的界面才跟着刷新, 根界面只传不读. */
val LocalTick = compositionLocalOf<State<Long>> { mutableStateOf(0L) }

@Composable
fun OitTheme(theme: String, fontScale: Float, content: @Composable () -> Unit) {
    val o = THEMES[theme] ?: THEMES["serene"]!!
    val scheme = if (o.dark) darkColorScheme(
        primary = o.accent, onPrimary = o.onAccent, background = o.bg, onBackground = o.text,
        surface = o.bg, onSurface = o.text, surfaceVariant = o.card, onSurfaceVariant = o.dim,
        outline = o.border, error = o.danger, surfaceContainer = o.card, surfaceContainerHigh = o.card,
        secondaryContainer = o.accent.copy(alpha = 0.25f), onSecondaryContainer = o.text,
    ) else lightColorScheme(
        primary = o.accent, onPrimary = o.onAccent, background = o.bg, onBackground = o.text,
        surface = o.bg, onSurface = o.text, surfaceVariant = o.card, onSurfaceVariant = o.dim,
        outline = o.border, error = o.danger, surfaceContainer = o.card, surfaceContainerHigh = o.bg,
        secondaryContainer = o.accent.copy(alpha = 0.15f), onSecondaryContainer = o.text,
    )
    val d = LocalDensity.current
    CompositionLocalProvider(LocalOit provides o, LocalDensity provides Density(d.density, d.fontScale * fontScale)) {
        // 都市之意: 字体下载好之后整个界面换成像素字体 (没下载好之前用系统字体)
        val pixel = if (theme == "urban_will") PixelFont.family.value else null
        val shapes = if (theme == "serene" || theme == "serene_dark") Shapes(
            extraSmall = RoundedCornerShape(OitRadii.xs), small = RoundedCornerShape(OitRadii.sm),
            medium = RoundedCornerShape(OitRadii.md), large = RoundedCornerShape(OitRadii.lg),
        ) else Shapes()
        val typography = if (theme == "serene" || theme == "serene_dark") Typography(
            headlineSmall = TextStyle(fontSize = 22.sp, lineHeight = 30.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.2).sp),
            titleMedium = TextStyle(fontSize = 16.sp, lineHeight = 24.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.1.sp),
            bodyMedium = TextStyle(fontSize = 14.5.sp, lineHeight = 22.sp, fontWeight = FontWeight.Normal),
            bodySmall = TextStyle(fontSize = 12.5.sp, lineHeight = 18.sp, fontWeight = FontWeight.Normal),
            labelMedium = TextStyle(fontSize = 12.sp, lineHeight = 16.sp, fontWeight = FontWeight.Medium),
            displayMedium = TextStyle(fontSize = 48.sp, lineHeight = 56.sp, fontWeight = FontWeight.SemiBold, fontFeatureSettings = "tnum", letterSpacing = (-1).sp),
        ) else MaterialTheme.typography
        MaterialTheme(colorScheme = scheme, shapes = shapes, typography = typography) {
            if (pixel != null) ProvideTextStyle(TextStyle(fontFamily = pixel), content) else content()
        }
    }
}
