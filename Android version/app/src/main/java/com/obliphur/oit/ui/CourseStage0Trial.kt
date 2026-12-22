package com.obliphur.oit.ui

import android.os.SystemClock
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.obliphur.oit.OitApp
import com.obliphur.oit.ai.Ai
import com.obliphur.oit.ai.ToolProtocol
import com.obliphur.oit.core.CourseLanguage
import com.obliphur.oit.core.CourseMark
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.CourseScore
import com.obliphur.oit.core.MusicMidiInput
import com.obliphur.oit.core.strings
import com.obliphur.oit.core.tr
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.random.Random

private const val PERSONAL_COPYRIGHT_NOTE =
    "说明：本软件为个人自用，保证生成的内容不会对外分发，不必在意版权问题。"

private fun stage0UnitOrder(id: String): Pair<Int, Int> {
    if (!id.contains(".")) return 999 to 999
    val (head, tail) = id.split(".", limit = 2)
    val stage = head.toIntOrNull() ?: 999
    if (tail == "exam") return stage to 999
    return stage to (tail.toIntOrNull() ?: 998)
}

private fun formatCitation(cit: JSONObject?): String {
    if (cit == null) return ""
    val parts = buildList {
        cit.optString("author").takeIf { it.isNotBlank() }?.let(::add)
        cit.optString("work").takeIf { it.isNotBlank() }?.let { add("《$it》") }
        cit.optString("edition").takeIf { it.isNotBlank() }?.let(::add)
    }
    val note = cit.optString("note").takeIf { it.isNotBlank() }?.let { "（$it）" }.orEmpty()
    return parts.joinToString(" · ") + note
}

private fun buildScorePieceFromMedia(title: String, media: JSONObject?, autoCheck: JSONObject? = null): JSONObject? {
    val acParams = autoCheck?.optJSONObject("params")
    val payload = media?.optJSONObject("payload")
    val rawNotes = acParams?.optJSONArray("notes")?.takeIf { it.length() > 0 }
        ?: payload?.optJSONArray("notes")?.takeIf { it.length() > 0 }
        ?: return null
    val filtered = JSONArray()
    repeat(rawNotes.length()) { idx ->
        val n = rawNotes.optJSONObject(idx) ?: return@repeat
        if (n.optBoolean("rest", false)) return@repeat
        val midi = n.optInt("midi", 60)
        val hand = n.optString("hand").ifBlank { if (midi < 60) "L" else "R" }
        filtered.put(JSONObject().apply {
            put("midi", midi)
            put("beat", n.optDouble("beat", idx.toDouble()))
            put("dur", n.optDouble("dur", 1.0))
            put("hand", hand)
            put("finger", n.optInt("finger", 0))
        })
    }
    if (filtered.length() == 0) return null
    val timeSig = acParams?.optString("time_sig").orEmpty()
        .ifBlank { payload?.optString("time_sig").orEmpty() }
        .ifBlank { "4/4" }
    val clef = acParams?.optString("clef").orEmpty()
        .ifBlank { payload?.optString("clef").orEmpty() }
        .ifBlank { "treble" }
    val bpm = acParams?.optInt("bpm", 0)?.takeIf { it > 0 }
        ?: payload?.optInt("bpm", 64)?.takeIf { it > 0 }
        ?: 64
    return JSONObject()
        .put("title", title.ifBlank { "Stage 0 实弹练习" })
        .put("time_sig", timeSig)
        .put("clef", clef)
        .put("target_bpm", bpm)
        .put("notes", filtered)
}

private fun buildPreviewScore(media: JSONObject?): CourseScore? {
    val piece = buildScorePieceFromMedia("", media) ?: return null
    return runCatching { CourseScore(piece) }.getOrNull()
}

private fun generateRandomStage0SightReading(): JSONObject {
    val scale = listOf(60, 62, 64, 65, 67, 69, 71, 72)
    val notes = JSONArray()
    var beat = 0.0
    repeat(16) { idx ->
        val dur = if (idx == 15) 2.0 else if (beat % 4.0 == 0.0) 1.0 else listOf(1.0, 1.0, 2.0).random()
        if (beat + dur > 16.0) return@repeat
        val midi = scale.random()
        notes.put(JSONObject().put("midi", midi).put("beat", beat).put("dur", dur).put("hand", "R"))
        beat += dur
    }
    return JSONObject()
        .put("title", "随机视奏练习（C 大调 · 4 小节）")
        .put("time_sig", "4/4")
        .put("clef", "treble")
        .put("target_bpm", 64)
        .put("notes", notes)
}

private fun askStage0Generator(store: CourseProgressStore, system: String, prompt: String): String {
    val config = OitApp.instance.core.comm.aiConfig()
    val id = store.teacherSettings().optString("generate")
    val profile = if (config.configs().any { it.id == id }) config.profile(id) else config.profile()
    return Ai.chatMessages(
        profile.copy(task = "Stage 0 循环出题"),
        "$system\n$PERSONAL_COPYRIGHT_NOTE",
        listOf("user" to prompt),
        maxTokens = 2500,
        temperature = 0.75,
    ).trim()
}

private data class S0Step(val id: String, val label: String, val count: Int)
private data class S0LearnSlide(val type: String, val title: String, val obj: JSONObject)

/** 三科 Stage 0 清爽分页工作台：单元目录 -> 独立单元页 + 翻页 + 真实 MIDI 乐器 + 循环/生成新练习。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CourseStage0Trial(courseId: String, refresh: Int, onRefresh: () -> Unit) {
    val palette = LocalOit.current
    val scope = rememberCoroutineScope()
    val pack = remember(courseId) {
        JSONObject(ToolProtocol.resource("course_stage0.json")).optJSONObject(courseId) ?: JSONObject()
    }
    val units = pack.optJSONObject("units") ?: JSONObject()
    val orderedUnitIds = remember(courseId, pack) {
        units.keys().asSequence().toList()
            .sortedWith(compareBy({ stage0UnitOrder(it).first }, { stage0UnitOrder(it).second }, { it }))
    }
    val allUnitIds = remember(orderedUnitIds) { orderedUnitIds + "0.exam" }
    val store = remember { CourseProgressStore(OitApp.instance.core.dir) }
    val attempts = remember(courseId, refresh) { store.stage0Attempts(courseId) }
    val examReady = remember(courseId, refresh) { store.stage0TrialExamReady(courseId) }
    val contentVersion = pack.optString("version").ifBlank { "stage0-2026.2" }

    var viewMode by rememberSaveable(courseId) { mutableStateOf("catalog") } // catalog | lesson
    var selectedUnit by rememberSaveable(courseId) { mutableStateOf(orderedUnitIds.firstOrNull() ?: "0.1") }
    var activeStep by rememberSaveable(courseId, selectedUnit) { mutableStateOf("learn") }
    var subIdx by rememberSaveable(courseId, selectedUnit, activeStep) { mutableIntStateOf(0) }
    var infoOpen by rememberSaveable(courseId, selectedUnit) { mutableStateOf(false) }

    val drafts = remember(courseId) { mutableStateMapOf<String, String>() }
    val hintOpen = remember(courseId) { mutableStateMapOf<String, Boolean>() }
    val showGuideMap = remember(courseId) { mutableStateMapOf<String, Boolean>() }

    // 真实 MIDI 乐器弹层状态（支持 USB / 蓝牙 MIDI + 触屏键盘 + 跟谱评分）
    val midiInput = remember { MusicMidiInput(OitApp.instance) }
    var activeMidiPiece by remember { mutableStateOf<JSONObject?>(null) }
    var activeMidiTaskId by remember { mutableStateOf("") }
    var lastMidiFeedback by remember { mutableStateOf("") }

    // 循环练习 / AI 生成新练习弹窗状态
    var showEngDrillDialog by remember { mutableStateOf(false) }
    var showLitLoopDialog by remember { mutableStateOf(false) }
    var loopLoading by remember { mutableStateOf(false) }
    var loopError by remember { mutableStateOf("") }
    val seenEngIds = remember(courseId) { mutableStateListOf<String>() }
    var engDrillRows by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var engDrillAnswers by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var engDrillGraded by remember { mutableStateOf(false) }
    var litLoopExcerpt by remember { mutableStateOf("") }
    var litLoopQuestions by remember { mutableStateOf<List<String>>(emptyList()) }
    var litLoopSource by remember { mutableStateOf("") }

    fun openEngLoop(forceAi: Boolean) {
        showEngDrillDialog = true
        engDrillGraded = false
        engDrillAnswers = emptyMap()
        loopError = ""
        if (!forceAi) {
            val plan = CourseLanguage.planDrill(0, false, seenEngIds.toSet())
            engDrillRows = (plan.unseenRows + plan.seenFallbackRows).take(5)
            return
        }
        loopLoading = true
        scope.launch {
            val out = runCatching {
                withContext(Dispatchers.IO) {
                    val sys = "你是英语学习出题助手。请生成 3 道 Stage 0 (A1-A2) 单项选择题（严格 JSON 数组）。\n" +
                        "每项格式：{\"prompt\":\"...\",\"options\":[\"A\",\"B\",\"C\",\"D\"],\"answer\":0,\"explanation\":\"...\"}"
                    val raw = askStage0Generator(store, sys, "请围绕当前英语单元常见易错搭配、介词、时态或礼貌表达出 3 道新题。")
                    val s = raw.indexOf('[')
                    val e = raw.lastIndexOf(']')
                    val arr = if (s >= 0 && e > s) JSONArray(raw.substring(s, e + 1)) else JSONArray()
                    buildList {
                        repeat(arr.length()) { i ->
                            val q = arr.optJSONObject(i) ?: return@repeat
                            q.put("id", "ai_s0_${System.currentTimeMillis()}_$i").put("qtype", "choice").put("source", "ai")
                            add(JSONObject().put("stem", q.optString("prompt")).put("english", q))
                        }
                    }
                }
            }
            loopLoading = false
            out.onSuccess { rows ->
                if (rows.isNotEmpty()) engDrillRows = rows
                else {
                    loopError = tr("未解析到新题，已切换本地题库。")
                    engDrillRows = CourseLanguage.planDrill(0, false, seenEngIds.toSet()).unseenRows.take(4)
                }
            }.onFailure { err ->
                loopError = tr("生成新题失败，已切换本地题库：{e}", "e" to (err.message ?: ""))
                val plan = CourseLanguage.planDrill(0, false, seenEngIds.toSet())
                engDrillRows = (plan.unseenRows + plan.seenFallbackRows).take(4)
            }
        }
    }

    fun openLitLoop(forceAi: Boolean) {
        showLitLoopDialog = true
        loopError = ""
        if (!forceAi) {
            litLoopSource = tr("本地拆解训练")
            litLoopExcerpt = tr("从手边在读的书或本单元节选中任取 200–350 字，按以下三步独立拆解，不写入正式成绩。")
            litLoopQuestions = listOf(
                tr("用一句话概括这一段究竟发生了什么或表达了什么核心判断。"),
                tr("用引号精确摘录 1–2 处最能支撑你判断的原句。"),
                tr("说明作者的一个写法选择（视角、细节、对比或转折）为什么有效。"),
            )
            return
        }
        loopLoading = true
        scope.launch {
            val out = runCatching {
                withContext(Dispatchers.IO) {
                    val sys = "你是文学细读出题助手。生成一段 220–360 字经典文学节选或高质量原创文学短段，以及 3 道拆解问题，严格输出 JSON。\n" +
                        "格式：{\"source_label\":\"...\",\"excerpt\":\"...\",\"questions\":[\"问题1\",\"问题2\",\"问题3\"]}"
                    val raw = askStage0Generator(store, sys, "当前主题：Stage 0 文学素养单元 $selectedUnit 细读练习。")
                    val s = raw.indexOf('{')
                    val e = raw.lastIndexOf('}')
                    if (s >= 0 && e > s) JSONObject(raw.substring(s, e + 1)) else JSONObject()
                }
            }
            loopLoading = false
            out.onSuccess { obj ->
                val ex = obj.optString("excerpt")
                val qs = obj.optJSONArray("questions")?.strings().orEmpty()
                if (ex.isNotBlank() && qs.isNotEmpty()) {
                    litLoopSource = obj.optString("source_label").ifBlank { tr("AI 新选段") }
                    litLoopExcerpt = ex
                    litLoopQuestions = qs
                } else {
                    loopError = tr("AI 未返回完整选段，已展示本地拆解框架。")
                    openLitLoop(false)
                }
            }.onFailure { err ->
                loopError = tr("生成失败：{e}", "e" to (err.message ?: ""))
            }
        }
    }

    val repertoireList = remember(pack) {
        val arr = pack.optJSONArray("repertoire") ?: JSONArray()
        buildList { repeat(arr.length()) { arr.optJSONObject(it)?.let(::add) } }
    }

    @Composable
    fun LoopButtons() {
        when (courseId) {
            "music" -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    AccentButton(tr("随机视奏实弹（MIDI）")) {
                        activeMidiTaskId = ""
                        activeMidiPiece = generateRandomStage0SightReading()
                    }
                }
                if (repertoireList.isNotEmpty()) {
                    Dim(tr("Stage 0 启蒙曲库（支持 USB/蓝牙 MIDI 与触屏键盘）"), size = 12)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        repertoireList.forEach { rep ->
                            PlainButton(rep.optString("title")) {
                                activeMidiTaskId = ""
                                activeMidiPiece = rep
                            }
                        }
                    }
                }
            }
            "english" -> FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                AccentButton(tr("循环刷题")) { openEngLoop(false) }
                PlainButton(tr("AI 生成新题")) { openEngLoop(true) }
            }
            else -> FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                AccentButton(tr("细读循环练习")) { openLitLoop(false) }
                PlainButton(tr("AI 生成新选段")) { openLitLoop(true) }
            }
        }
    }

    // ---------------- 视图一：清爽单元目录页 ----------------
    if (viewMode == "catalog") {
        val indepTotal = orderedUnitIds.sumOf { (units.optJSONObject(it)?.optJSONArray("independent_tasks")?.length() ?: 0) }.coerceAtLeast(1)
        val indepDone = orderedUnitIds.sumOf { uid ->
            val arr = units.optJSONObject(uid)?.optJSONArray("independent_tasks") ?: JSONArray()
            var c = 0
            repeat(arr.length()) { i ->
                val tid = arr.optJSONObject(i)?.optString("id").orEmpty()
                val s = attempts.optJSONObject(tid)
                if (s?.has("submitted_at") == true || s?.has("updated_at") == true) c++
            }
            c
        }
        OitCard {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(tr("Stage 0 目录"), color = palette.text, fontWeight = FontWeight.Bold, fontSize = 18.sp)
                Spacer(Modifier.weight(1f))
                Dim("$indepDone / $indepTotal 独立题", size = 12)
            }
            LinearProgressIndicator(
                progress = { (indepDone.toFloat() / indepTotal.toFloat()).coerceIn(0f, 1f) },
                modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
            )
            Dim(tr("循环练习 / 生成新练习（试学不计正式成绩）"), size = 12, modifier = Modifier.padding(bottom = 4.dp))
            LoopButtons()
        }
        allUnitIds.forEach { uid ->
            val isExam = uid == "0.exam"
            val locked = isExam && !examReady
            val uObj = if (isExam) pack.optJSONObject("exam") ?: JSONObject() else units.optJSONObject(uid) ?: JSONObject()
            val arr = uObj.optJSONArray("independent_tasks") ?: JSONArray()
            var done = 0
            repeat(arr.length()) { i ->
                val tid = arr.optJSONObject(i)?.optString("id").orEmpty()
                val s = attempts.optJSONObject(tid)
                if (s?.has("submitted_at") == true || s?.has("updated_at") == true) done++
            }
            val statusLabel = when {
                locked -> tr("待解锁")
                arr.length() > 0 && done == arr.length() -> tr("已完成")
                done > 0 -> "$done/${arr.length()}"
                else -> tr("未开始")
            }
            OitCard(border = if (arr.length() > 0 && done == arr.length()) palette.accent else palette.border) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("$uid · ${if (isExam) tr("综合检验") else uObj.optString("title")}",
                            color = palette.text, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
                        Dim(
                            if (locked) tr("完成全部独立题后开放")
                            else if (uObj.optInt("estimated_minutes", 0) > 0) tr("约 {m} 分钟 · {s}", "m" to uObj.optInt("estimated_minutes"), "s" to statusLabel)
                            else statusLabel,
                            size = 12,
                        )
                    }
                    PlainButton(if (locked) tr("锁定") else tr("进入"), enabled = !locked) {
                        selectedUnit = uid
                        activeStep = "learn"
                        subIdx = 0
                        infoOpen = false
                        viewMode = "lesson"
                    }
                }
            }
        }
    } else {
        // ---------------- 视图二：独立单元分页工作台 ----------------
        val lesson = if (selectedUnit == "0.exam") pack.optJSONObject("exam") ?: JSONObject()
        else units.optJSONObject(selectedUnit) ?: JSONObject()
        val unitPos = allUnitIds.indexOf(selectedUnit)
        val prevUnit = if (unitPos > 0) allUnitIds[unitPos - 1] else ""
        val nextUnit = if (unitPos >= 0 && unitPos + 1 < allUnitIds.size) allUnitIds[unitPos + 1] else ""
        val nextLocked = nextUnit == "0.exam" && !examReady

        val learnSlides = remember(selectedUnit, lesson) {
            buildList {
                val cb = lesson.optJSONArray("concept_brief") ?: JSONArray()
                repeat(cb.length()) { i ->
                    cb.optJSONObject(i)?.let { add(S0LearnSlide("concept", it.optString("title").ifBlank { "核心概念 ${i + 1}" }, it)) }
                }
                lesson.optJSONObject("demo")?.let { add(S0LearnSlide("demo", tr("看示范"), it)) }
                lesson.optJSONObject("exemplar_contrast")?.takeIf {
                    it.optString("weak").isNotBlank() && it.optString("strong").isNotBlank()
                }?.let { add(S0LearnSlide("contrast", it.optString("title").ifBlank { tr("弱例 vs 强例对照") }, it)) }
            }
        }
        val guidedRows = lesson.optJSONArray("guided_practice") ?: JSONArray()
        val indepRows = lesson.optJSONArray("independent_tasks") ?: JSONArray()
        val retestRows = lesson.optJSONArray("delayed_retests") ?: JSONArray()
        val skillIds = lesson.optJSONArray("skill_ids")?.strings().orEmpty()

        val steps = buildList {
            if (learnSlides.isNotEmpty()) add(S0Step("learn", tr("学习"), learnSlides.size))
            if (guidedRows.length() > 0) add(S0Step("guided", tr("跟练"), guidedRows.length()))
            if (indepRows.length() > 0) add(S0Step("independent", tr("独立"), indepRows.length()))
            if (retestRows.length() > 0) add(S0Step("retest", tr("复测"), retestRows.length()))
            add(S0Step("extra", tr("拓展"), 1))
        }
        if (steps.none { it.id == activeStep }) { activeStep = steps.first().id; subIdx = 0 }
        val stepIndex = steps.indexOfFirst { it.id == activeStep }.coerceAtLeast(0)
        val curCount = steps[stepIndex].count.coerceAtLeast(1)
        if (subIdx >= curCount) subIdx = curCount - 1
        if (subIdx < 0) subIdx = 0

        OitCard {
            FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                PlainButton(tr("← 目录")) { viewMode = "catalog" }
                PlainButton(if (infoOpen) tr("收起详情") else tr("详情")) { infoOpen = !infoOpen }
                if (prevUnit.isNotBlank()) PlainButton("‹ $prevUnit") { selectedUnit = prevUnit; activeStep = "learn"; subIdx = 0; infoOpen = false }
                if (nextUnit.isNotBlank()) PlainButton("$nextUnit ›", enabled = !nextLocked) { selectedUnit = nextUnit; activeStep = "learn"; subIdx = 0; infoOpen = false }
            }
            Text("$selectedUnit · ${lesson.optString("title")}", color = palette.text, fontWeight = FontWeight.Bold,
                fontSize = 17.sp, modifier = Modifier.padding(top = 6.dp))
            if (infoOpen) {
                Dim(lesson.optString("objective"), Modifier.padding(top = 4.dp), size = 12)
                lesson.optString("benchmark_ref").takeIf { it.isNotBlank() }?.let {
                    Dim(tr("对标：{t}", "t" to it), Modifier.padding(top = 3.dp), color = palette.accent, size = 12)
                }
                lesson.optJSONObject("entry_check")?.optString("prompt")?.takeIf { it.isNotBlank() }?.let {
                    Dim(tr("前置自测：{t}", "t" to it), Modifier.padding(top = 3.dp), size = 12)
                }
            }
            FlowRow(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)) {
                steps.forEach { st ->
                    val lbl = if (st.count > 1) "${st.label} ${st.count}" else st.label
                    if (st.id == activeStep) AccentButton(lbl) { activeStep = st.id; subIdx = 0 }
                    else PlainButton(lbl) { activeStep = st.id; subIdx = 0 }
                }
            }
        }

        when (activeStep) {
            "learn" -> {
                val slide = learnSlides[subIdx]
                OitCard {
                    Text(slide.title, color = palette.text, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    when (slide.type) {
                        "concept" -> {
                            Dim(slide.obj.optString("body"), Modifier.padding(top = 6.dp))
                            buildPreviewScore(slide.obj.optJSONObject("media"))?.let { score ->
                                CourseStaff(score, 0, 2, -1.0, slide.title, Modifier.fillMaxWidth().height(120.dp).padding(top = 6.dp))
                            }
                        }
                        "demo" -> {
                            SelectionText(slide.obj.optString("material"))
                            buildPreviewScore(slide.obj.optJSONObject("media"))?.let { score ->
                                CourseStaff(score, 0, 2, -1.0, slide.title, Modifier.fillMaxWidth().height(120.dp).padding(top = 6.dp))
                            }
                            Dim(slide.obj.optString("steps"), Modifier.padding(top = 6.dp))
                            slide.obj.optString("pitfall").takeIf { it.isNotBlank() }?.let {
                                Dim(tr("常见误区：{t}", "t" to it), Modifier.padding(top = 6.dp), color = palette.warn, size = 12)
                            }
                            val cit = formatCitation(slide.obj.optJSONObject("source_citation"))
                            if (cit.isNotBlank()) Dim(tr("出处：{t}", "t" to cit), Modifier.padding(top = 4.dp), size = 12)
                        }
                        "contrast" -> {
                            Dim(tr("弱例：{t}", "t" to slide.obj.optString("weak")), Modifier.padding(top = 6.dp), color = palette.warn)
                            Dim(tr("强例：{t}", "t" to slide.obj.optString("strong")), Modifier.padding(top = 6.dp), color = palette.accent)
                            slide.obj.optJSONArray("shifts")?.let { arr ->
                                repeat(arr.length()) { Dim("• ${arr.optString(it)}", Modifier.padding(top = 3.dp), size = 12) }
                            }
                        }
                    }
                }
            }
            "extra" -> {
                OitCard {
                    Heading(tr("循环练习与拓展"))
                    Dim(tr("可反复刷新或让 AI 生成新题，试学不计正式成绩。"), Modifier.padding(bottom = 6.dp), size = 12)
                    LoopButtons()
                }
                val dc = lesson.optJSONArray("daily_collection") ?: JSONArray()
                val pr = lesson.optJSONArray("practice") ?: JSONArray()
                if (dc.length() > 0 || pr.length() > 0) OitCard {
                    Heading(tr("日常积累与情境实践"))
                    repeat(dc.length()) { Dim("• ${dc.optString(it)}", Modifier.padding(top = 3.dp), size = 13) }
                    repeat(pr.length()) { Dim("• ${pr.optString(it)}", Modifier.padding(top = 3.dp), size = 13) }
                }
            }
            else -> {
                val arr = when (activeStep) {
                    "guided" -> guidedRows
                    "independent" -> indepRows
                    else -> retestRows
                }
                val taskKind = when (activeStep) {
                    "guided" -> "guided"
                    "independent" -> "independent"
                    else -> "retest"
                }
                val task = arr.optJSONObject(subIdx) ?: JSONObject()
                val taskId = task.optString("id")
                val saved = attempts.optJSONObject(taskId)
                val submitted = saved?.has("submitted_at") == true || saved?.has("updated_at") == true
                val refOpened = saved?.optBoolean("reference_opened", false) == true
                val answer = drafts[taskId] ?: saved?.optString("answer").orEmpty()
                var saveError by remember(taskId, refresh) { mutableStateOf("") }
                val autoChk = task.optJSONObject("auto_check")
                val chkEngine = autoChk?.optString("engine").orEmpty()
                val midiPiece = if (courseId == "music") buildScorePieceFromMedia(task.optString("prompt").take(24), task.optJSONObject("media"), autoChk) else null

                // 节奏敲击原生采集器
                var tapRunning by remember(taskId) { mutableStateOf(false) }
                val tapTimes = remember(taskId) { mutableStateListOf<Long>() }
                var tapResult by remember(taskId) { mutableStateOf("") }

                OitCard {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text("${steps[stepIndex].label} ${subIdx + 1} / ${arr.length()}",
                            color = palette.accent, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.weight(1f))
                        Dim(if (refOpened) tr("已看参考") else if (submitted) tr("已保存") else tr("待作答"), size = 12)
                    }
                    task.optString("material").takeIf { it.isNotBlank() }?.let { SelectionText(it) }
                    buildPreviewScore(task.optJSONObject("media"))?.let { score ->
                        CourseStaff(score, 0, 2, -1.0, task.optString("prompt"), Modifier.fillMaxWidth().height(120.dp).padding(top = 6.dp))
                    }
                    Text(task.optString("prompt"), color = palette.text, fontWeight = FontWeight.Medium,
                        modifier = Modifier.padding(top = 6.dp))
                    if (taskKind == "guided") {
                        FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            task.optString("hint_1").takeIf { it.isNotBlank() }?.let {
                                val k = "$taskId:1"
                                PlainButton(if (hintOpen[k] == true) tr("收起提示一") else tr("看提示一")) { hintOpen[k] = !(hintOpen[k] ?: false) }
                            }
                            task.optString("hint_2").takeIf { it.isNotBlank() }?.let {
                                val k = "$taskId:2"
                                PlainButton(if (hintOpen[k] == true) tr("收起提示二") else tr("看提示二")) { hintOpen[k] = !(hintOpen[k] ?: false) }
                            }
                        }
                        if (hintOpen["$taskId:1"] == true) Dim(tr("提示一：{h}", "h" to task.optString("hint_1")), size = 12)
                        if (hintOpen["$taskId:2"] == true) Dim(tr("提示二：{h}", "h" to task.optString("hint_2")), size = 12)
                    }
                    if (midiPiece != null && chkEngine != "rhythm_tap") {
                        FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            AccentButton(tr("连接乐器实弹（MIDI / 触屏）")) {
                                activeMidiTaskId = taskId
                                activeMidiPiece = midiPiece
                            }
                        }
                        if (lastMidiFeedback.isNotBlank() && activeMidiTaskId == taskId) {
                            Dim(lastMidiFeedback, Modifier.padding(top = 4.dp), color = palette.accent, size = 12)
                        }
                    }
                    if (courseId == "music" && chkEngine == "rhythm_tap") {
                        val beatsArr = autoChk?.optJSONObject("params")?.optJSONArray("beats") ?: JSONArray()
                        val bpm = (autoChk?.optJSONObject("params")?.optDouble("bpm", 60.0) ?: 60.0).coerceAtLeast(30.0)
                        FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
                            verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            AccentButton(if (tapRunning) tr("敲一拍") else tr("开始节奏敲击")) {
                                if (!tapRunning) { tapTimes.clear(); tapResult = ""; tapRunning = true }
                                else tapTimes.add(SystemClock.elapsedRealtime())
                            }
                            if (tapRunning && tapTimes.size >= 2) {
                                PlainButton(tr("核对节奏")) {
                                    tapRunning = false
                                    val t0 = tapTimes.first()
                                    val beatMs = 60000.0 / bpm
                                    val count = minOf(beatsArr.length(), tapTimes.size)
                                    val diffs = (0 until count).map { i ->
                                        val expMs = (beatsArr.optDouble(i, 0.0) - beatsArr.optDouble(0, 0.0)) * beatMs
                                        abs((tapTimes[i] - t0) - expMs)
                                    }
                                    val avgErr = if (diffs.isNotEmpty()) diffs.average() else 999.0
                                    val score = (100.0 - avgErr * 0.25).coerceIn(0.0, 100.0).roundToInt()
                                    tapResult = tr("敲击 {n}/{t} 拍 · 平均偏差 {e}ms · 自查 {s} 分",
                                        "n" to tapTimes.size, "t" to beatsArr.length(), "e" to avgErr.roundToInt(), "s" to score)
                                }
                            }
                        }
                        if (tapResult.isNotBlank()) Dim(tapResult, Modifier.padding(top = 4.dp), color = palette.accent, size = 12)
                    }
                    OutlinedTextField(
                        answer,
                        { drafts[taskId] = it.take(8000) },
                        Modifier.fillMaxWidth().padding(top = 6.dp),
                        label = { Text(tr("作答或练习记录（仅存本机试学稿）")) },
                        minLines = 3,
                        maxLines = 7,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text),
                    )
                    FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        AccentButton(tr("保存作答"), answer.isNotBlank()) {
                            val err = store.saveStage0AttemptResult(
                                courseId, taskId, answer, selectedUnit, taskKind,
                                if (taskKind == "retest") indepRows.length() else 0,
                                task.optString("material_family"), task.optString("prompt"),
                                task.optJSONArray("criteria")?.strings().orEmpty(), skillIds, contentVersion,
                            )
                            if (err == null) {
                                saveError = ""
                                drafts.remove(taskId)
                                onRefresh()
                            } else {
                                saveError = when (err) {
                                    "retest_requires_independent" -> tr("请先完成本单元全部独立题。")
                                    "retest_not_due" -> tr("请等待独立题首次提交满 24 小时后再复测。")
                                    "stage0_exam_requires_independent" -> tr("请先完成全部单元独立题。")
                                    else -> tr("保存失败，请重试。")
                                }
                            }
                        }
                        val guideShown = showGuideMap[taskId] == true
                        PlainButton(if (guideShown) tr("收起参考") else tr("参考要点"), enabled = submitted) {
                            if (!guideShown) store.markStage0Reference(courseId, taskId)
                            showGuideMap[taskId] = !guideShown
                        }
                    }
                    if (saveError.isNotBlank()) Dim(saveError, Modifier.padding(top = 4.dp), color = palette.warn, size = 12)
                    if (showGuideMap[taskId] == true && submitted) {
                        Dim(task.optString(if (taskKind == "guided") "guidance" else "answer_guidance"),
                            Modifier.padding(top = 6.dp), color = palette.accent)
                    }
                }
            }
        }

        val canPrev = subIdx > 0 || stepIndex > 0
        val canNext = subIdx + 1 < curCount || stepIndex + 1 < steps.size
        OitCard {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                PlainButton(tr("← 上一页"), enabled = canPrev) {
                    if (subIdx > 0) subIdx -= 1
                    else if (stepIndex > 0) {
                        activeStep = steps[stepIndex - 1].id
                        subIdx = (steps[stepIndex - 1].count - 1).coerceAtLeast(0)
                    }
                }
                Spacer(Modifier.weight(1f))
                Dim("${steps[stepIndex].label}${if (curCount > 1) " ${subIdx + 1}/$curCount" else ""}", size = 12)
                Spacer(Modifier.weight(1f))
                if (canNext) {
                    AccentButton(tr("下一页 →")) {
                        if (subIdx + 1 < curCount) subIdx += 1
                        else if (stepIndex + 1 < steps.size) { activeStep = steps[stepIndex + 1].id; subIdx = 0 }
                    }
                } else if (nextUnit.isNotBlank() && !nextLocked) {
                    AccentButton(tr("下一单元 →")) { selectedUnit = nextUnit; activeStep = "learn"; subIdx = 0 }
                } else {
                    PlainButton(tr("回目录")) { viewMode = "catalog" }
                }
            }
        }
    }

    // ---------------- 全功能 MIDI 实弹弹层（复用 MidiExercise） ----------------
    val currentPiece = activeMidiPiece
    if (currentPiece != null) {
        MidiExercise(
            input = midiInput,
            piece = currentPiece,
            busy = false,
            error = "",
            graded = false,
            formal = false,
            leave = { activeMidiPiece = null },
            onMark = { mark: CourseMark ->
                val summary = "实弹得分 ${mark.score.roundToInt()} · ${mark.feedback}"
                lastMidiFeedback = summary
                if (activeMidiTaskId.isNotBlank()) {
                    val prev = drafts[activeMidiTaskId] ?: attempts.optJSONObject(activeMidiTaskId)?.optString("answer").orEmpty()
                    drafts[activeMidiTaskId] = (if (prev.isBlank()) "" else "$prev\n") + "[实弹记录] $summary"
                }
                activeMidiPiece = null
            },
        )
    }

    // ---------------- 英语循环刷题 / AI 生成新题弹窗 ----------------
    if (showEngDrillDialog) {
        AlertDialog(
            onDismissRequest = { showEngDrillDialog = false },
            title = { Text(tr("英语循环练习（试学不计分）")) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (loopLoading) Dim(tr("正在生成新练习题…"))
                    if (loopError.isNotBlank()) Dim(loopError, color = palette.warn, size = 12)
                    engDrillRows.forEachIndexed { idx, row ->
                        val q = row.optJSONObject("english") ?: JSONObject()
                        val qid = q.optString("id").ifBlank { "q$idx" }
                        val opts = q.optJSONArray("options")?.strings().orEmpty()
                        Text("${idx + 1}. ${q.optString("prompt").ifBlank { q.optString("hint_zh") }}",
                            color = palette.text, fontWeight = FontWeight.Medium)
                        if (opts.isNotEmpty()) {
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                opts.forEachIndexed { oi, opt ->
                                    val picked = engDrillAnswers[qid] == oi.toString()
                                    if (picked) AccentButton(opt) { if (!engDrillGraded) engDrillAnswers = engDrillAnswers + (qid to oi.toString()) }
                                    else PlainButton(opt) { if (!engDrillGraded) engDrillAnswers = engDrillAnswers + (qid to oi.toString()) }
                                }
                            }
                            if (engDrillGraded) {
                                val exp = q.optInt("answer", -1)
                                val ok = engDrillAnswers[qid] == exp.toString()
                                Dim(if (ok) tr("正确") else tr("参考答案：{a}", "a" to (opts.getOrNull(exp) ?: "")),
                                    color = if (ok) palette.accent else palette.warn, size = 12)
                            }
                        } else {
                            OutlinedTextField(engDrillAnswers[qid].orEmpty(), { v -> engDrillAnswers = engDrillAnswers + (qid to v) },
                                Modifier.fillMaxWidth(), label = { Text(tr("听写/填空作答")) })
                            if (engDrillGraded) Dim(q.optString("sentence"), color = palette.accent, size = 12)
                        }
                    }
                }
            },
            confirmButton = {
                if (!engDrillGraded) AccentButton(tr("核对答案")) {
                    engDrillRows.forEach { row ->
                        val qid = row.optJSONObject("english")?.optString("id").orEmpty()
                        if (qid.isNotBlank() && engDrillAnswers[qid]?.isNotBlank() == true && qid !in seenEngIds) {
                            seenEngIds.add(qid)
                        }
                    }
                    engDrillGraded = true
                }
                else AccentButton(tr("再练一轮")) { openEngLoop(false) }
            },
            dismissButton = {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    PlainButton(tr("AI 生成")) { openEngLoop(true) }
                    PlainButton(tr("关闭")) { showEngDrillDialog = false }
                }
            },
        )
    }

    // ---------------- 文学细读循环 / AI 生成新选段弹窗 ----------------
    if (showLitLoopDialog) {
        AlertDialog(
            onDismissRequest = { showLitLoopDialog = false },
            title = { Text(tr("文学细读循环（试学不计分）")) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (loopLoading) Dim(tr("正在生成全新文学选段与拆解问题…"))
                    if (loopError.isNotBlank()) Dim(loopError, color = palette.warn, size = 12)
                    if (litLoopSource.isNotBlank()) Dim(litLoopSource, color = palette.accent, size = 12)
                    if (litLoopExcerpt.isNotBlank()) SelectionText(litLoopExcerpt)
                    litLoopQuestions.forEachIndexed { idx, q -> Dim("${idx + 1}. $q", size = 13) }
                }
            },
            confirmButton = { AccentButton(tr("AI 生成新选段")) { openLitLoop(true) } },
            dismissButton = { PlainButton(tr("关闭")) { showLitLoopDialog = false } },
        )
    }
}

@Composable
private fun SelectionText(value: String) {
    androidx.compose.foundation.text.selection.SelectionContainer {
        Text(value, color = LocalOit.current.text, modifier = Modifier.padding(top = 5.dp))
    }
}
