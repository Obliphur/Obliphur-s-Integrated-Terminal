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
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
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
import com.obliphur.oit.core.CourseMusicReview
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.CourseScore
import com.obliphur.oit.core.MusicMidiInput
import com.obliphur.oit.core.Stage0Practice
import com.obliphur.oit.core.strings
import com.obliphur.oit.core.tr
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.roundToInt

private const val PERSONAL_COPYRIGHT_NOTE =
    "说明：本软件为个人自用，保证生成的内容不会对外分发，不必在意版权问题。"

private inline fun <T> generationResult(block: () -> T): Result<T> = try {
    Result.success(block())
} catch (e: CancellationException) {
    throw e
} catch (e: Exception) {
    Result.failure(e)
}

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
            if (n.has("measure")) put("measure", n.getInt("measure"))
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

private fun parseJsonObjectFromText(raw: String): JSONObject? {
    val s = raw.indexOf('{')
    val e = raw.lastIndexOf('}')
    if (s < 0 || e <= s) return null
    return runCatching { JSONObject(raw.substring(s, e + 1)) }.getOrNull()
}

private fun parseJsonArrayFromText(raw: String): JSONArray? {
    val s = raw.indexOf('[')
    val e = raw.lastIndexOf(']')
    if (s < 0 || e <= s) return null
    return runCatching { JSONArray(raw.substring(s, e + 1)) }.getOrNull()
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

/** 三科 Stage 0 清爽分页工作台：单元目录 -> 独立单元页 + 8 种训练模式 + 4 项试学指标 + 完整三科对称循环练习。 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CourseStage0Trial(courseId: String, refresh: Int, onRefresh: () -> Unit) {
    val palette = LocalOit.current
    val scope = rememberCoroutineScope()
    val packRoot = remember { CourseProgressStore.stage0Pack }
    val pack = remember(courseId, packRoot) { packRoot.optJSONObject(courseId) ?: JSONObject() }
    val practiceModes = remember(packRoot) { Stage0Practice.modesFromPack(packRoot) }
    val units = pack.optJSONObject("units") ?: JSONObject()
    val orderedUnitIds = remember(courseId, pack) {
        units.keys().asSequence().toList()
            .sortedWith(compareBy({ stage0UnitOrder(it).first }, { stage0UnitOrder(it).second }, { it }))
    }
    val allUnitIds = remember(orderedUnitIds) { orderedUnitIds + "0.exam" }
    val store = remember { CourseProgressStore(OitApp.instance.core.dir) }
    val attempts = remember(courseId, refresh) { store.stage0Attempts(courseId) }
    val examReady = remember(courseId, refresh) { store.stage0TrialExamReady(courseId) }
    var recommended by remember(courseId, refresh) { mutableStateOf("") }
    LaunchedEffect(courseId, refresh) {
        recommended = withContext(Dispatchers.Default) {
            runCatching {
                if (!store.adaptiveTeachingEnabled()) ""
                else com.obliphur.oit.core.AdaptivePlanner.coursePlan(courseId, store).optString("recommended_next")
            }.getOrDefault("")
        }
    }
    val trialMetrics = remember(courseId, refresh) { store.stage0TrialMetrics(courseId) }
    val contentVersion = pack.optString("version").ifBlank { "stage0-2026.2" }

    var viewMode by rememberSaveable(courseId) { mutableStateOf("catalog") } // catalog | lesson
    var selectedUnit by rememberSaveable(courseId) { mutableStateOf(orderedUnitIds.firstOrNull() ?: "0.1") }
    var activeStep by rememberSaveable(courseId, selectedUnit) { mutableStateOf("learn") }
    var subIdx by rememberSaveable(courseId, selectedUnit, activeStep) { mutableIntStateOf(0) }
    var infoOpen by rememberSaveable(courseId, selectedUnit) { mutableStateOf(false) }
    var practiceMode by rememberSaveable(courseId) { mutableStateOf("similar") }
    var showAllModes by rememberSaveable(courseId) { mutableStateOf(false) }

    val drafts = remember(courseId) { mutableStateMapOf<String, String>() }
    val hintOpen = remember(courseId) { mutableStateMapOf<String, Boolean>() }
    val showGuideMap = remember(courseId) { mutableStateMapOf<String, Boolean>() }

    fun unitObjOf(uid: String): JSONObject =
        if (uid == "0.exam") pack.optJSONObject("exam") ?: JSONObject()
        else units.optJSONObject(uid) ?: JSONObject()

    fun currentSpec(uid: String): JSONObject =
        Stage0Practice.unitPracticeSpec(packRoot, courseId, uid, unitObjOf(uid))

    fun currentPromptContext(uid: String): String {
        val weak = store.stage0RecentWeakTags(courseId, uid)
        return Stage0Practice.buildStage0PromptContext(
            courseId = courseId,
            unitId = uid,
            unitObj = unitObjOf(uid),
            practiceMode = practiceMode,
            weakTags = weak,
            packRoot = packRoot,
            modes = practiceModes,
        )
    }

    // 真实 MIDI 乐器弹层状态（支持 USB / 蓝牙 MIDI + 触屏键盘 + 跟谱评分）
    val midiInput = remember { MusicMidiInput(OitApp.instance) }
    DisposableEffect(midiInput) { onDispose { midiInput.close() } }
    var activeMidiPiece by remember { mutableStateOf<JSONObject?>(null) }
    var activeMidiTaskId by remember { mutableStateOf("") }
    var activeMidiStartMs by remember { mutableLongStateOf(0L) }
    var activeMidiSource by remember { mutableStateOf("sight_reading") }
    var lastMidiFeedback by remember(selectedUnit) { mutableStateOf("") }
    LaunchedEffect(activeMidiPiece) { if (activeMidiPiece != null) lastMidiFeedback = "" }
    var lastTake by remember(selectedUnit) { mutableStateOf<CourseMusicReview?>(null) }
    var lastDesignSheet by remember { mutableStateOf<JSONObject?>(null) }
    var designLoading by remember { mutableStateOf(false) }
    var designError by remember { mutableStateOf("") }
    var designSeq by remember { mutableIntStateOf(0) }

    // 音乐：乐理与练耳循环弹窗
    var showMusicTheoryDialog by remember { mutableStateOf(false) }
    var mtQuestions by remember { mutableStateOf<List<Stage0Practice.MusicTheoryQuestion>>(emptyList()) }
    var mtAnswers by remember { mutableStateOf<Map<String, Int>>(emptyMap()) }
    var mtGraded by remember { mutableStateOf(false) }
    var mtStartMs by remember { mutableLongStateOf(0L) }
    var mtPlayTrigger by remember { mutableIntStateOf(0) }
    var mtPlaySeq by remember { mutableStateOf<List<List<Int>>>(emptyList()) }
    val previewPiano = remember { CoursePiano() }

    if (showMusicTheoryDialog) {
        val owner = LocalLifecycleOwner.current
        LaunchedEffect(owner) {
            owner.repeatOnLifecycle(Lifecycle.State.STARTED) {
                try {
                    previewPiano.play()
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    OitApp.instance.core.toast(tr("无法播放声音"), "warn")
                } finally {
                    previewPiano.silence()
                    mtPlaySeq = emptyList()
                }
            }
        }
        LaunchedEffect(mtPlayTrigger) {
            if (mtPlayTrigger > 0 && mtPlaySeq.isNotEmpty()) {
                for (chord in mtPlaySeq) {
                    if (!owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED) || mtPlaySeq.isEmpty()) break
                    chord.forEach { previewPiano.key(it, true) }
                    try { delay(480) } finally { previewPiano.silence() }
                    delay(120)
                }
            }
        }
    }

    // 英语循环刷题 & AI 写作弹窗状态
    var showEngDrillDialog by remember { mutableStateOf(false) }
    var showEngWritingDialog by remember { mutableStateOf(false) }
    var loopLoading by remember { mutableStateOf(false) }
    var loopError by remember { mutableStateOf("") }
    var loopSeq by remember { mutableIntStateOf(0) }
    val seenEngIds = remember(courseId, selectedUnit) { mutableStateListOf<String>() }
    var engDrillRows by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var engDrillAnswers by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var engDrillGraded by remember { mutableStateOf(false) }
    var engDrillSource by remember { mutableStateOf("local") }
    var engDrillStartMs by remember { mutableLongStateOf(0L) }

    var engWriteTask by remember { mutableStateOf<JSONObject?>(null) }
    var engWriteDraft by remember { mutableStateOf("") }
    var engWriteCheck by remember { mutableStateOf<Stage0Practice.WritingCheckResult?>(null) }
    var engWriteShowNatural by remember { mutableStateOf(false) }
    var engWriteShowAdvanced by remember { mutableStateOf(false) }
    var engWriteStartMs by remember { mutableLongStateOf(0L) }
    var engWriteSavedMsg by remember { mutableStateOf("") }

    // 文学循环练习弹窗状态
    var showLitLoopDialog by remember { mutableStateOf(false) }
    var litTaskType by remember { mutableStateOf("close_reading") } // close_reading | paired_comparison | imitation_rewrite | short_critique
    var litMaterialMode by remember { mutableStateOf("ai_new") } // ai_new | custom
    var litCustomExcerpt by remember { mutableStateOf("") }
    var litLoopExcerpt by remember { mutableStateOf("") }
    var litLoopQuestions by remember { mutableStateOf<List<String>>(emptyList()) }
    var litLoopSource by remember { mutableStateOf("") }
    var litLoopAnswer by remember { mutableStateOf("") }
    var litLoopStartMs by remember { mutableLongStateOf(0L) }
    var litLoopSavedMsg by remember { mutableStateOf("") }

    fun openMusicTheoryLoop(uid: String) {
        mtQuestions = Stage0Practice.generateMusicTheoryDrill(uid, 5)
        mtAnswers = emptyMap()
        mtGraded = false
        mtStartMs = SystemClock.elapsedRealtime()
        mtPlaySeq = emptyList()
        showMusicTheoryDialog = true
    }

    fun launchMusicSightReading(uid: String, useAiDesign: Boolean) {
        val seq = ++designSeq
        designError = ""
        designLoading = false
        val spec = currentSpec(uid)
        if (!useAiDesign) {
            lastDesignSheet = null
            activeMidiTaskId = ""
            activeMidiSource = "procedural_sight_reading"
            activeMidiStartMs = SystemClock.elapsedRealtime()
            activeMidiPiece = Stage0Practice.generateUnitSightReading(uid, spec)
            return
        }
        designLoading = true
        scope.launch {
            val out = generationResult {
                withContext(Dispatchers.IO) {
                    val ctx = currentPromptContext(uid)
                    val sys = "你是钢琴视奏练习设计助手。不要直接生成音符列表，只输出严格 JSON 设计单，由程序在单元白名单内钳制并合成乐谱。\n" +
                        "JSON 格式：{\"mood\":\"...\",\"bpm\":64,\"time_sig\":\"4/4\",\"rhythm_focus\":\"basic|eighth|dotted\",\"practice_steps\":[\"步骤1\",\"步骤2\"],\"self_check_focus\":[\"要点1\",\"要点2\"]}"
                    val raw = askStage0Generator(store, sys, "$ctx\n请为该单元生成一份简短视奏练习设计单。")
                    parseJsonObjectFromText(raw) ?: JSONObject()
                }
            }
            if (seq != designSeq || uid != selectedUnit) return@launch
            designLoading = false
            out.onSuccess { sheet ->
                val hasSheet = sheet.optString("mood").isNotBlank() || sheet.optString("time_sig").isNotBlank() || sheet.optInt("bpm", 0) > 0
                if (hasSheet) {
                    lastDesignSheet = sheet
                    activeMidiTaskId = ""
                    activeMidiSource = "ai_design_sight_reading"
                    activeMidiStartMs = SystemClock.elapsedRealtime()
                    activeMidiPiece = Stage0Practice.generateUnitSightReading(uid, spec, sheet)
                } else {
                    designError = tr("未解析到设计单，已按单元规则合成乐谱。")
                    activeMidiTaskId = ""
                    activeMidiSource = "procedural_sight_reading"
                    activeMidiStartMs = SystemClock.elapsedRealtime()
                    activeMidiPiece = Stage0Practice.generateUnitSightReading(uid, spec)
                }
            }.onFailure { err ->
                designError = tr("设计单生成失败，已用本地规则合成：{e}", "e" to (err.message ?: ""))
                activeMidiTaskId = ""
                activeMidiSource = "procedural_sight_reading"
                activeMidiStartMs = SystemClock.elapsedRealtime()
                activeMidiPiece = Stage0Practice.generateUnitSightReading(uid, spec)
            }
        }
    }

    fun openEngLoop(uid: String, forceAi: Boolean) {
        fun localPlan() = CourseLanguage.planDrill(0, false, store.englishDoneIds(uid) + seenEngIds)
        val seq = ++loopSeq
        showEngDrillDialog = true
        engDrillGraded = false
        engDrillAnswers = emptyMap()
        engDrillStartMs = SystemClock.elapsedRealtime()
        loopError = ""
        if (!forceAi) {
            loopLoading = false
            engDrillSource = "local"
            val plan = localPlan()
            engDrillRows = (plan.unseenRows + plan.seenFallbackRows).take(5)
            return
        }
        engDrillSource = "ai"
        loopLoading = true
        scope.launch {
            val out = generationResult {
                withContext(Dispatchers.IO) {
                    val ctx = currentPromptContext(uid)
                    val sys = "你是英语素养出题助手。严格按给定单元上下文与训练模式生成 3 道单项选择题（仅输出 JSON 数组）。\n" +
                        "每项格式：{\"prompt\":\"...\",\"options\":[\"A\",\"B\",\"C\",\"D\"],\"answer\":0,\"explanation\":\"...\",\"weak_tag\":\"...\"}"
                    val raw = askStage0Generator(store, sys, "$ctx\n请围绕以上要求出 3 道全新选择题。")
                    val arr = parseJsonArrayFromText(raw) ?: JSONArray()
                    buildList {
                        repeat(arr.length()) { i ->
                            val q = arr.optJSONObject(i) ?: return@repeat
                            val stem = q.optString("prompt").trim()
                            val opts = q.optJSONArray("options")?.strings().orEmpty().map { it.trim() }
                            val explanation = q.optString("explanation").trim()
                            val answer = q.optInt("answer", -1)
                            if (stem.isEmpty() || opts.size != 4 || opts.any { it.isEmpty() } ||
                                answer !in 0..3 || explanation.isEmpty()) return@repeat
                            q.put("id", "ai_s0_${System.currentTimeMillis()}_${i}_${java.util.UUID.randomUUID().toString().take(6)}")
                                .put("qtype", "choice").put("source", "ai")
                                .put("prompt", stem.take(280))
                                .put("options", JSONArray(opts.map { it.take(180) }))
                                .put("answer", answer)
                                .put("explanation", explanation.take(280))
                            add(JSONObject().put("stem", stem).put("english", q))
                        }
                    }
                }
            }
            if (seq != loopSeq || uid != selectedUnit) return@launch
            loopLoading = false
            out.onSuccess { rows ->
                if (rows.isNotEmpty()) engDrillRows = rows
                else {
                    loopError = tr("未解析到新题，已切换本地题库。")
                    engDrillSource = "local"
                    val plan = localPlan()
                    engDrillRows = (plan.unseenRows + plan.seenFallbackRows).take(4)
                }
            }.onFailure { err ->
                loopError = tr("生成新题失败，已切换本地题库：{e}", "e" to (err.message ?: ""))
                engDrillSource = "local"
                val plan = localPlan()
                engDrillRows = (plan.unseenRows + plan.seenFallbackRows).take(4)
            }
        }
    }

    fun openEngWriting(uid: String) {
        val seq = ++loopSeq
        showEngWritingDialog = true
        engWriteTask = null
        engWriteDraft = ""
        engWriteCheck = null
        engWriteShowNatural = false
        engWriteShowAdvanced = false
        engWriteSavedMsg = ""
        engWriteStartMs = SystemClock.elapsedRealtime()
        loopError = ""
        loopLoading = true
        val spec = currentSpec(uid)
        val minW = spec.optJSONObject("allowed_range")?.optInt("min_words", 35)?.coerceAtLeast(20) ?: 35
        scope.launch {
            val out = generationResult {
                withContext(Dispatchers.IO) {
                    val ctx = currentPromptContext(uid)
                    val sys = "你是英语写作命题助手。严格依据给定单元上下文与训练模式生成 1 道写作任务，仅输出 JSON。\n" +
                        "格式：{\"title\":\"...\",\"scenario_zh\":\"中文场景\",\"prompt_en\":\"英文题目\",\"must_include\":[\"要点1\",\"要点2\"],\"min_words\":$minW,\"natural_exemplar\":\"自然日常版英文范文\",\"advanced_exemplar\":\"进阶凝练版英文范文\"}"
                    val raw = askStage0Generator(store, sys, "$ctx\n请生成 1 道紧扣本单元能力的短写作任务，并给出两档范文。")
                    parseJsonObjectFromText(raw) ?: JSONObject()
                }
            }
            if (seq != loopSeq || uid != selectedUnit) return@launch
            loopLoading = false
            out.onSuccess { obj ->
                if (obj.optString("prompt_en").isNotBlank()) {
                    engWriteTask = obj.put("min_words", obj.optInt("min_words", minW).coerceAtLeast(20))
                } else {
                    loopError = tr("AI 未返回完整写作题，已加载本地兜底任务。")
                    engWriteTask = JSONObject()
                        .put("title", "$uid 短写作练习")
                        .put("scenario_zh", "向同学简要说明你今晚的安排，并自然改期到明天。")
                        .put("prompt_en", "Write a short message to reschedule your meeting from tonight to tomorrow afternoon. Give one clear reason and suggest a time.")
                        .put("must_include", JSONArray(listOf("说明原定时间冲突", "提出新的具体时间", "礼貌收尾")))
                        .put("min_words", minW)
                        .put("natural_exemplar", "Hi Alex, sorry to ask at the last minute, but something came up tonight and I can't make it. Could we move our chat to tomorrow at 3 p.m. instead? Let me know if that works for you.")
                        .put("advanced_exemplar", "Hi Alex, an urgent task came up tonight, so I need to reschedule our meeting. Would tomorrow at 3 p.m. work on your end? Thanks for being flexible.")
                }
            }.onFailure { err ->
                loopError = tr("生成失败，已加载本地任务：{e}", "e" to (err.message ?: ""))
                engWriteTask = JSONObject()
                    .put("title", "$uid 短写作练习")
                    .put("scenario_zh", "向同事说明你需要晚一点回复邮件，并承诺明确时间。")
                    .put("prompt_en", "Write a brief reply explaining why you need more time before confirming the plan and when you will get back to them.")
                    .put("must_include", JSONArray(listOf("感谢对方来信", "说明需要确认的事项", "给出明确回复时间")))
                    .put("min_words", minW)
                    .put("natural_exemplar", "Thanks for your message. I need to double-check a few details before I confirm the plan. I'll get back to you by tomorrow morning. Hope that works for you.")
                    .put("advanced_exemplar", "Thank you for reaching out. I am verifying a couple of details before finalizing the plan and will follow up by tomorrow morning.")
            }
        }
    }

    fun litTaskLabel(type: String): String = when (type) {
        "paired_comparison" -> tr("双文本对照")
        "imitation_rewrite" -> tr("片段仿写")
        "short_critique" -> tr("开放短评")
        else -> tr("细读")
    }

    fun generateLitLoop(uid: String, forceAi: Boolean) {
        val seq = ++loopSeq
        loopLoading = false
        loopError = ""
        litLoopSavedMsg = ""
        litLoopStartMs = SystemClock.elapsedRealtime()
        if (litMaterialMode == "custom" && litCustomExcerpt.trim().length < 40) {
            loopError = tr("请先粘贴至少 40 字的自定义选段。")
            return
        }
        if (!forceAi && litMaterialMode != "custom") {
            litLoopSource = "${tr("本地拆解")} · ${litTaskLabel(litTaskType)}"
            litLoopExcerpt = tr("从手边在读的书或本单元节选中任取 200–380 字，按以下三步完成「{t}」，不写入正式成绩。", "t" to litTaskLabel(litTaskType))
            litLoopQuestions = when (litTaskType) {
                "paired_comparison" -> listOf(
                    tr("两段文本分别表达了什么核心判断或情绪？"),
                    tr("各摘录 1 处原句，对比它们在视角或语气上的差异。"),
                    tr("说明这种差异各自服务于什么表达效果。"),
                )
                "imitation_rewrite" -> listOf(
                    tr("找出原段最关键的一个写法选择（动作细节/句式节奏/对比）。"),
                    tr("换一个日常场景仿写 120–200 字，保留该写法但避免照抄原句。"),
                    tr("写一句自评：你保留了什么、又改动了什么？"),
                )
                "short_critique" -> listOf(
                    tr("提出一个明确的小判断（不要只写“写得很好”）。"),
                    tr("用引号摘录 1–2 处原文证据支撑你的判断。"),
                    tr("补充一处可能的局限或另一种解读角度。"),
                )
                else -> listOf(
                    tr("用 1–2 句话压缩这一段究竟发生了什么或推进了什么观点。"),
                    tr("用引号精确摘录 1–2 处最能支撑你判断的原句。"),
                    tr("说明作者的一个写法选择为什么有效。"),
                )
            }
            return
        }
        loopLoading = true
        scope.launch {
            val out = generationResult {
                withContext(Dispatchers.IO) {
                    val ctx = currentPromptContext(uid)
                    val taskDesc = when (litTaskType) {
                        "paired_comparison" -> "双文本对照（输出两段短文并列对照，每段 120–180 字）"
                        "imitation_rewrite" -> "片段仿写（提供示范短段与仿写指令）"
                        "short_critique" -> "开放短评（提供观点鲜明的短段与短评问题）"
                        else -> "文本细读（220–360 字短段与拆解问题）"
                    }
                    val matHint = if (litMaterialMode == "custom") {
                        "使用以下用户粘贴的选段设计问题（excerpt 字段请直接保留原文）：\n${litCustomExcerpt.trim().take(2000)}"
                    } else {
                        "请新生成一段原创或经典短段作为练习素材。"
                    }
                    val sys = "你是文学素养出题助手。严格按单元目标、skill_ids、训练模式和任务类型生成练习，仅输出 JSON。\n" +
                        "格式：{\"source_label\":\"...\",\"excerpt\":\"...\",\"questions\":[\"问题1\",\"问题2\",\"问题3\"]}"
                    val raw = askStage0Generator(store, sys, "$ctx\n任务类型：$taskDesc\n$matHint")
                    parseJsonObjectFromText(raw) ?: JSONObject()
                }
            }
            if (seq != loopSeq || uid != selectedUnit) return@launch
            loopLoading = false
            out.onSuccess { obj ->
                val ex = obj.optString("excerpt").ifBlank { if (litMaterialMode == "custom") litCustomExcerpt.trim() else "" }
                val qs = obj.optJSONArray("questions")?.strings().orEmpty()
                if (ex.isNotBlank() && qs.isNotEmpty()) {
                    litLoopSource = obj.optString("source_label").ifBlank { "${tr("AI 新选段")} · ${litTaskLabel(litTaskType)}" }
                    litLoopExcerpt = ex
                    litLoopQuestions = qs
                } else {
                    loopError = tr("AI 未返回完整选段，已展示本地拆解框架。")
                    litMaterialMode = "ai_new"
                    generateLitLoop(uid, false)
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
    fun ModeSelectorBar() {
        val primaryModes = Stage0Practice.PRIMARY_MODE_IDS.map { Stage0Practice.modeMeta(it, practiceModes) }
        val extraModes = practiceModes.filter { it.id !in Stage0Practice.PRIMARY_MODE_IDS }
        val list = if (showAllModes) primaryModes + extraModes else primaryModes
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                list.forEach { m ->
                    if (m.id == practiceMode) AccentButton(m.shortLabel) { practiceMode = m.id }
                    else PlainButton(m.shortLabel) { practiceMode = m.id }
                }
                if (extraModes.isNotEmpty()) {
                    PlainButton(if (showAllModes) tr("收起") else "+${extraModes.size}") { showAllModes = !showAllModes }
                }
            }
        }
    }

    @Composable
    fun MetricsSummaryCard() {
        val iDone = trialMetrics.optInt("independent_done", 0)
        val iTotal = trialMetrics.optInt("independent_total", 0)
        val firstRate = trialMetrics.optInt("first_independent_rate", 0)
        val retDone = trialMetrics.optInt("retest_done", 0)
        val retChars = trialMetrics.optInt("retest_avg_chars", 0)
        val novelCnt = trialMetrics.optInt("novel_practice_count", 0)
        val ratio = trialMetrics.optDouble("time_ratio", 0.0)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Column {
                Dim(tr("独立进度"), size = 11)
                Text("$iDone/$iTotal · 首独立 $firstRate%", color = palette.accent, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
            }
            Column {
                Dim(tr("延后复测"), size = 11)
                Text("$retDone 题 · 均 ${retChars} 字", color = palette.text, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
            }
            Column {
                Dim(tr("陌生加练"), size = 11)
                Text("$novelCnt 次", color = palette.text, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
            }
            Column {
                Dim(tr("练/学时长比"), size = 11)
                Text(String.format("%.2fx", ratio), color = palette.text, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
            }
        }
    }

    @Composable
    fun LoopButtons(targetUnitId: String) {
        when (courseId) {
            "music" -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    AccentButton(tr("随机视奏实弹")) { launchMusicSightReading(targetUnitId, false) }
                    PlainButton(if (designLoading) tr("设计中…") else tr("AI 设计单+合成"), enabled = !designLoading) {
                        launchMusicSightReading(targetUnitId, true)
                    }
                    PlainButton(tr("乐理与练耳")) { openMusicTheoryLoop(targetUnitId) }
                }
                if (activeMidiTaskId.isBlank() && lastMidiFeedback.isNotBlank()) {
                    Dim(lastMidiFeedback, color = palette.accent, size = 12)
                    lastTake?.let { PerformanceReview(it) }
                }
                if (designError.isNotBlank()) Dim(designError, color = palette.warn, size = 12)
                lastDesignSheet?.let { sheet ->
                    val stepsText = sheet.optJSONArray("practice_steps")?.strings()?.joinToString("；").orEmpty()
                    val checksText = sheet.optJSONArray("self_check_focus")?.strings()?.joinToString("；").orEmpty()
                    if (stepsText.isNotBlank() || checksText.isNotBlank()) {
                        Dim(
                            buildString {
                                if (sheet.optString("mood").isNotBlank()) append("风格：${sheet.optString("mood")} · ")
                                if (stepsText.isNotBlank()) append("步骤：$stepsText")
                                if (checksText.isNotBlank()) append(" | 自查：$checksText")
                            },
                            size = 12,
                            color = palette.accent,
                        )
                    }
                }
                if (repertoireList.isNotEmpty()) {
                    Dim(tr("启蒙曲库"), size = 12)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        repertoireList.forEach { rep ->
                            PlainButton(rep.optString("title")) {
                                designSeq++
                                designLoading = false
                                activeMidiTaskId = ""
                                activeMidiSource = "repertoire"
                                activeMidiStartMs = SystemClock.elapsedRealtime()
                                activeMidiPiece = rep
                            }
                        }
                    }
                }
            }
            "english" -> FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                AccentButton(tr("循环刷题")) { openEngLoop(targetUnitId, false) }
                PlainButton(tr("AI 生成新题")) { openEngLoop(targetUnitId, true) }
                PlainButton(tr("AI 生成写作任务")) { openEngWriting(targetUnitId) }
            }
            else -> FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                AccentButton(tr("细读循环练习")) {
                    litLoopAnswer = ""
                    showLitLoopDialog = true
                    if (litLoopQuestions.isEmpty()) generateLitLoop(targetUnitId, false)
                }
                PlainButton(tr("AI 生成新选段")) {
                    litLoopAnswer = ""
                    litMaterialMode = "ai_new"
                    showLitLoopDialog = true
                    generateLitLoop(targetUnitId, true)
                }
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
            MetricsSummaryCard()
            Spacer(Modifier.height(8.dp))
            ModeSelectorBar()
            Spacer(Modifier.height(8.dp))
            LoopButtons(selectedUnit)
        }
        allUnitIds.forEach { uid ->
            val isExam = uid == "0.exam"
            val locked = isExam && !examReady
            val uObj = unitObjOf(uid)
            val specObj = Stage0Practice.unitPracticeSpec(packRoot, courseId, uid, uObj)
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
                            else statusLabel,
                            size = 12,
                        )
                    }
                    PlainButton(if (locked) tr("锁定") else if (uid == recommended) "继续学习" else tr("进入"), enabled = !locked) {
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
        val lesson = unitObjOf(selectedUnit)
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
                            Stage0Material(slide.obj)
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
                    MetricsSummaryCard()
                    Spacer(Modifier.height(8.dp))
                    ModeSelectorBar()
                    Spacer(Modifier.height(8.dp))
                    LoopButtons(selectedUnit)
                }
                val unitLogs = remember(courseId, selectedUnit, refresh) {
                    store.unitPracticeLogs(courseId, selectedUnit).takeLast(5).reversed()
                }
                if (unitLogs.isNotEmpty()) OitCard {
                    Heading(tr("本单元近期加练"))
                    unitLogs.forEach { row ->
                        val mLabel = Stage0Practice.modeMeta(row.optString("mode"), practiceModes).shortLabel
                        val sc = row.optDouble("score").takeIf { it.isFinite() }?.let { "${it.roundToInt()}分" } ?: "已记录"
                        Dim("• $mLabel · ${row.optString("task_type").ifBlank { row.optString("source") }} · $sc", size = 12)
                    }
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
                var tapReview by remember(taskId) { mutableStateOf<CourseMusicReview?>(null) }

                OitCard {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text("${steps[stepIndex].label} ${subIdx + 1} / ${arr.length()}",
                            color = palette.accent, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.weight(1f))
                        Dim(if (refOpened) tr("已看参考") else if (submitted) tr("已保存") else tr("待作答"), size = 12)
                    }
                    Stage0Material(task)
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
                                designSeq++
                                designLoading = false
                                activeMidiTaskId = taskId
                                activeMidiSource = "unit_task"
                                activeMidiStartMs = SystemClock.elapsedRealtime()
                                activeMidiPiece = midiPiece
                            }
                        }
                        if (lastMidiFeedback.isNotBlank() && activeMidiTaskId == taskId) {
                            Dim(lastMidiFeedback, Modifier.padding(top = 4.dp), color = palette.accent, size = 12)
                            lastTake?.let { PerformanceReview(it) }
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
                                    tapReview = CourseMusicReview.rhythm(List(beatsArr.length()) { beatsArr.getDouble(it) },
                                        tapTimes.map { (it - t0) / 1000.0 }, bpm, midiPiece?.optString("time_sig"))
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
                        if (tapResult.isNotBlank()) {
                            Dim(tapResult, Modifier.padding(top = 4.dp), color = palette.accent, size = 12)
                            tapReview?.let { PerformanceReview(it) }
                        }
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
                        var saving by remember(courseId, taskId) { mutableStateOf(false) }
                        AccentButton(tr("保存作答"), answer.isNotBlank() && !saving) {
                            val unit = selectedUnit
                            saving = true
                            scope.launch {
                                try {
                                    val err = withContext(Dispatchers.IO) {
                                        store.saveStage0AttemptResult(
                                            courseId, taskId, answer, unit, taskKind,
                                            if (taskKind == "retest") indepRows.length() else 0,
                                            task.optString("material_family"), task.optString("prompt"),
                                            task.optJSONArray("criteria")?.strings().orEmpty(), skillIds, contentVersion,
                                        )
                                    }
                                    if (err == null) {
                                        saveError = ""
                                        // 等待写盘期间允许继续编辑，不能删掉用户刚输入的新内容。
                                        if (drafts[taskId] == answer) drafts.remove(taskId)
                                        onRefresh()
                                    } else {
                                        saveError = when (err) {
                                            "retest_requires_independent" -> tr("请先完成本单元全部独立题。")
                                            "retest_not_due" -> tr("请等待独立题首次提交满 24 小时后再复测。")
                                            "stage0_exam_requires_independent" -> tr("请先完成全部单元独立题。")
                                            else -> tr("保存失败，请重试。")
                                        }
                                    }
                                } finally {
                                    saving = false
                                }
                            }
                        }
                        val guideShown = showGuideMap[taskId] == true
                        PlainButton(if (guideShown) tr("收起参考") else tr("参考要点"), enabled = submitted) {
                            if (!guideShown) scope.launch(Dispatchers.IO) { store.markStage0Reference(courseId, taskId) }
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
        key(currentPiece) {
        MidiExercise(
            input = midiInput,
            piece = currentPiece,
            busy = false,
            error = "",
            graded = false,
            formal = false,
            leave = { designSeq++; designLoading = false; activeMidiPiece = null },
            onMark = { mark, take ->
                lastTake = take
                val durSec = if (activeMidiStartMs > 0L) ((SystemClock.elapsedRealtime() - activeMidiStartMs) / 1000L).toInt().coerceAtLeast(1) else 0
                val summary = "实弹得分 ${mark.score.roundToInt()} · ${mark.feedback}"
                lastMidiFeedback = summary
                if (activeMidiTaskId.isNotBlank()) {
                    val prev = drafts[activeMidiTaskId] ?: attempts.optJSONObject(activeMidiTaskId)?.optString("answer").orEmpty()
                    drafts[activeMidiTaskId] = (if (prev.isBlank()) "" else "$prev\n") + "[实弹记录] $summary"
                } else {
                    val pieceTitle = currentPiece.optString("title")
                    val srcMode = activeMidiSource
                    val unitSnap = selectedUnit
                    val modeSnap = practiceMode
                    scope.launch(Dispatchers.IO) {
                        store.appendUnitPracticeLog(
                            courseId = "music",
                            unitId = unitSnap,
                            mode = modeSnap,
                            source = srcMode,
                            score = mark.score,
                            assisted = false,
                            novel = srcMode != "repertoire",
                            taskType = "sight_reading",
                            materialRef = pieceTitle,
                            durationSec = durSec,
                        )
                        withContext(Dispatchers.Main) { onRefresh() }
                    }
                }
                designSeq++
                designLoading = false
                activeMidiPiece = null
            },
        )
        }
    }

    // ---------------- 音乐：乐理与练耳循环弹窗 ----------------
    if (showMusicTheoryDialog) {
        AlertDialog(
            onDismissRequest = { showMusicTheoryDialog = false },
            title = { Text(tr("乐理与练耳循环 · {u}", "u" to selectedUnit)) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    mtQuestions.forEachIndexed { idx, q ->
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text("${idx + 1}. ${q.prompt}", color = palette.text, fontWeight = FontWeight.Medium)
                            buildPreviewScore(q.previewNotes)?.let { sc ->
                                CourseStaff(sc, 0, 1, -1.0, q.prompt, Modifier.fillMaxWidth().height(92.dp))
                            }
                            if (q.playSequence.isNotEmpty()) {
                                PlainButton(tr("试听")) {
                                    mtPlaySeq = q.playSequence
                                    mtPlayTrigger++
                                }
                            }
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                q.options.forEachIndexed { oi, opt ->
                                    val picked = mtAnswers[q.id] == oi
                                    if (picked) AccentButton(opt) { if (!mtGraded) mtAnswers = mtAnswers + (q.id to oi) }
                                    else PlainButton(opt) { if (!mtGraded) mtAnswers = mtAnswers + (q.id to oi) }
                                }
                            }
                            if (mtGraded) {
                                val ok = mtAnswers[q.id] == q.answerIndex
                                Dim(if (ok) tr("正确 · {e}", "e" to q.explanation) else tr("误 · {e}", "e" to q.explanation),
                                    color = if (ok) palette.accent else palette.warn, size = 12)
                            }
                        }
                    }
                }
            },
            confirmButton = {
                if (!mtGraded) AccentButton(tr("核对答案")) {
                    mtGraded = true
                    val correct = mtQuestions.count { mtAnswers[it.id] == it.answerIndex }
                    val score = if (mtQuestions.isNotEmpty()) correct * 100.0 / mtQuestions.size else 0.0
                    val durSec = ((SystemClock.elapsedRealtime() - mtStartMs) / 1000L).toInt().coerceAtLeast(1)
                    val unitSnap = selectedUnit
                    val modeSnap = practiceMode
                    val weakSnap = if (correct < mtQuestions.size) listOf("music:$unitSnap:theory") else emptyList()
                    scope.launch(Dispatchers.IO) {
                        store.appendUnitPracticeLog(
                            courseId = "music",
                            unitId = unitSnap,
                            mode = modeSnap,
                            source = "music_theory_loop",
                            score = score,
                            assisted = false,
                            novel = true,
                            weakTags = weakSnap,
                            taskType = "theory_ear",
                            materialRef = "unit_$unitSnap",
                            durationSec = durSec,
                        )
                        withContext(Dispatchers.Main) { onRefresh() }
                    }
                } else AccentButton(tr("再练一组")) { openMusicTheoryLoop(selectedUnit) }
            },
            dismissButton = { PlainButton(tr("关闭")) { showMusicTheoryDialog = false } },
        )
    }

    // ---------------- 英语：循环刷题 / AI 生成新题弹窗 ----------------
    if (showEngDrillDialog) {
        AlertDialog(
            onDismissRequest = { showEngDrillDialog = false; loopSeq++; loopLoading = false },
            title = { Text(tr("英语循环练习 · {u}", "u" to selectedUnit)) },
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
                                val expText = opts.getOrNull(exp) ?: ""
                                val explanation = q.optString("explanation")
                                Dim(
                                    if (ok) tr("正确") else tr("参考答案：{a}", "a" to expText) + (if (explanation.isNotBlank()) " · $explanation" else ""),
                                    color = if (ok) palette.accent else palette.warn,
                                    size = 12,
                                )
                            }
                        } else {
                            q.optString("sentence").takeIf { it.isNotBlank() }?.let { sentence ->
                                key(qid) { CourseEnglishPlayer(sentence) }
                            }
                            OutlinedTextField(engDrillAnswers[qid].orEmpty(), { v -> engDrillAnswers = engDrillAnswers + (qid to v) },
                                Modifier.fillMaxWidth(), label = { Text(tr("听写/填空作答")) })
                            if (engDrillGraded) Dim(q.optString("sentence"), color = palette.accent, size = 12)
                        }
                    }
                }
            },
            confirmButton = {
                if (!engDrillGraded) AccentButton(tr("核对答案")) {
                    var okCount = 0
                    val answeredIds = mutableSetOf<String>()
                    val weak = mutableListOf<String>()
                    engDrillRows.forEachIndexed { idx, row ->
                        val q = row.optJSONObject("english") ?: JSONObject()
                        val qid = q.optString("id").ifBlank { "q$idx" }
                        val ans = engDrillAnswers[qid].orEmpty()
                        if (ans.isNotBlank() && q.optString("id").isNotBlank()) answeredIds.add(qid)
                        if (q.has("options")) {
                            if (ans == q.optInt("answer", -1).toString()) okCount++
                            else q.optString("weak_tag").ifBlank { "english:$selectedUnit:choice" }.let(weak::add)
                        } else if (ans.isNotBlank()) {
                            val mark = CourseLanguage.check(q, ans)
                            if (mark.score >= 75.0) okCount++ else weak.add("english:$selectedUnit:dictation")
                        }
                    }
                    val score = if (engDrillRows.isNotEmpty()) okCount * 100.0 / engDrillRows.size else 0.0
                    val durSec = ((SystemClock.elapsedRealtime() - engDrillStartMs) / 1000L).toInt().coerceAtLeast(1)
                    val unitSnap = selectedUnit
                    val modeSnap = practiceMode
                    val srcSnap = engDrillSource
                    val doneSnap = answeredIds.toList()
                    seenEngIds.addAll(doneSnap - seenEngIds.toSet())
                    engDrillGraded = true
                    scope.launch(Dispatchers.IO) {
                        store.appendUnitPracticeLog(
                            courseId = "english",
                            unitId = unitSnap,
                            mode = modeSnap,
                            source = srcSnap,
                            score = score,
                            assisted = false,
                            novel = srcSnap == "ai",
                            weakTags = weak,
                            taskType = "drill",
                            materialRef = "unit_$unitSnap",
                            durationSec = durSec,
                            doneIds = doneSnap,
                        )
                        withContext(Dispatchers.Main) { onRefresh() }
                    }
                }
                else AccentButton(tr("再练一轮")) { openEngLoop(selectedUnit, false) }
            },
            dismissButton = {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    PlainButton(tr("AI 生成"), !loopLoading) { openEngLoop(selectedUnit, true) }
                    PlainButton(tr("关闭")) { showEngDrillDialog = false; loopSeq++; loopLoading = false }
                }
            },
        )
    }

    // ---------------- 英语：AI 生成写作任务弹窗 ----------------
    if (showEngWritingDialog) {
        AlertDialog(
            onDismissRequest = { showEngWritingDialog = false; loopSeq++; loopLoading = false },
            title = { Text(tr("英语写作任务 · {u}", "u" to selectedUnit)) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (loopLoading) Dim(tr("正在生成写作任务…"))
                    if (loopError.isNotBlank()) Dim(loopError, color = palette.warn, size = 12)
                    engWriteTask?.let { task ->
                        val minWords = task.optInt("min_words", 35).coerceAtLeast(20)
                        Text(task.optString("title"), color = palette.text, fontWeight = FontWeight.Bold)
                        task.optString("scenario_zh").takeIf { it.isNotBlank() }?.let { Dim(it, size = 12) }
                        SelectionText(task.optString("prompt_en"))
                        val must = task.optJSONArray("must_include")?.strings().orEmpty()
                        if (must.isNotEmpty()) {
                            Dim(tr("必需要点：{t}", "t" to must.joinToString("；")), size = 12, color = palette.accent)
                        }
                        Dim(tr("最低词数：{n} 词", "n" to minWords), size = 12)
                        OutlinedTextField(
                            engWriteDraft,
                            { engWriteDraft = it.take(4000) },
                            Modifier.fillMaxWidth(),
                            label = { Text(tr("英文写作作答")) },
                            minLines = 4,
                            maxLines = 8,
                        )
                        engWriteCheck?.let { chk ->
                            val statusColor = if (chk.ok) palette.accent else palette.warn
                            Dim(tr("词数：{w}/{m}", "w" to chk.wordCount, "m" to chk.minWords), color = statusColor, size = 12)
                            chk.spacingIssues.forEach { Dim("• $it", color = palette.warn, size = 12) }
                            chk.chinglishHits.forEach { hit ->
                                Dim("• ${hit.before} → ${hit.after}（${hit.reason}）", color = palette.warn, size = 12)
                            }
                            if (chk.ok) Dim(tr("本地自查通过"), color = palette.accent, size = 12)
                        }
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            PlainButton(if (engWriteShowNatural) tr("收起自然日常版") else tr("自然日常版范文")) {
                                engWriteShowNatural = !engWriteShowNatural
                            }
                            PlainButton(if (engWriteShowAdvanced) tr("收起进阶凝练版") else tr("进阶凝练版范文")) {
                                engWriteShowAdvanced = !engWriteShowAdvanced
                            }
                        }
                        if (engWriteShowNatural) {
                            Dim(task.optString("natural_exemplar"), color = palette.accent, size = 12)
                        }
                        if (engWriteShowAdvanced) {
                            Dim(task.optString("advanced_exemplar"), color = palette.accent, size = 12)
                        }
                        if (engWriteSavedMsg.isNotBlank()) Dim(engWriteSavedMsg, color = palette.accent, size = 12)
                    }
                }
            },
            confirmButton = {
                AccentButton(tr("自查并记录"), !loopLoading && engWriteTask != null && engWriteDraft.isNotBlank()) {
                    val task = engWriteTask ?: return@AccentButton
                    val minW = task.optInt("min_words", 35).coerceAtLeast(20)
                    val chk = Stage0Practice.checkEnglishWriting(engWriteDraft, minW)
                    engWriteCheck = chk
                    val weak = buildList {
                        if (chk.wordCount < minW) add("english:$selectedUnit:length")
                        if (chk.spacingIssues.isNotEmpty()) add("english:$selectedUnit:punctuation")
                        if (chk.chinglishHits.isNotEmpty()) add("english:$selectedUnit:chinglish")
                    }
                    val score = (100.0 - (if (chk.wordCount < minW) 25.0 else 0.0) - chk.spacingIssues.size * 8.0 - chk.chinglishHits.size * 10.0)
                        .coerceIn(0.0, 100.0)
                    val durSec = ((SystemClock.elapsedRealtime() - engWriteStartMs) / 1000L).toInt().coerceAtLeast(1)
                    val unitSnap = selectedUnit
                    val modeSnap = practiceMode
                    val assistedSnap = engWriteShowNatural || engWriteShowAdvanced
                    val matSnap = task.optString("title")
                    engWriteSavedMsg = tr("已记录到加练日志（不影响结业记录）")
                    scope.launch(Dispatchers.IO) {
                        store.appendUnitPracticeLog(
                            courseId = "english",
                            unitId = unitSnap,
                            mode = modeSnap,
                            source = "ai_writing",
                            score = score,
                            assisted = assistedSnap,
                            novel = true,
                            weakTags = weak,
                            taskType = "writing",
                            materialRef = matSnap,
                            durationSec = durSec,
                        )
                        withContext(Dispatchers.Main) { onRefresh() }
                    }
                }
            },
            dismissButton = {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    PlainButton(tr("换一题"), !loopLoading) { openEngWriting(selectedUnit) }
                    PlainButton(tr("关闭")) { showEngWritingDialog = false; loopSeq++; loopLoading = false }
                }
            },
        )
    }

    // ---------------- 文学：多任务类型细读循环弹窗 ----------------
    if (showLitLoopDialog) {
        AlertDialog(
            onDismissRequest = { showLitLoopDialog = false; loopSeq++; loopLoading = false },
            title = { Text(tr("文学循环练习 · {u}", "u" to selectedUnit)) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        listOf(
                            "close_reading" to "细读",
                            "paired_comparison" to "双文本对照",
                            "imitation_rewrite" to "片段仿写",
                            "short_critique" to "开放短评",
                        ).forEach { (id, label) ->
                            if (litTaskType == id) AccentButton(label, !loopLoading) { litTaskType = id }
                            else PlainButton(label, !loopLoading) { litTaskType = id }
                        }
                    }
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        if (litMaterialMode == "ai_new") AccentButton(tr("默认新选段"), !loopLoading) { litMaterialMode = "ai_new" }
                        else PlainButton(tr("默认新选段"), !loopLoading) { litMaterialMode = "ai_new" }
                        if (litMaterialMode == "custom") AccentButton(tr("粘贴自定义选段"), !loopLoading) { litMaterialMode = "custom" }
                        else PlainButton(tr("粘贴自定义选段"), !loopLoading) { litMaterialMode = "custom" }
                    }
                    if (litMaterialMode == "custom") {
                        OutlinedTextField(
                            litCustomExcerpt,
                            { litCustomExcerpt = it.take(3000) },
                            Modifier.fillMaxWidth(),
                            enabled = !loopLoading,
                            label = { Text(tr("粘贴自定义选段")) },
                            minLines = 3,
                            maxLines = 6,
                        )
                    }
                    if (loopLoading) Dim(tr("正在生成选段与拆解问题…"))
                    if (loopError.isNotBlank()) Dim(loopError, color = palette.warn, size = 12)
                    if (litLoopSource.isNotBlank()) Dim(litLoopSource, color = palette.accent, size = 12)
                    if (litLoopExcerpt.isNotBlank()) SelectionText(litLoopExcerpt)
                    litLoopQuestions.forEachIndexed { idx, q -> Dim("${idx + 1}. $q", size = 13) }
                    OutlinedTextField(
                        litLoopAnswer,
                        { litLoopAnswer = it.take(4000) },
                        Modifier.fillMaxWidth(),
                        label = { Text(tr("作答记录")) },
                        minLines = 3,
                        maxLines = 6,
                    )
                    if (litLoopSavedMsg.isNotBlank()) Dim(litLoopSavedMsg, color = palette.accent, size = 12)
                }
            },
            confirmButton = {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    PlainButton(tr("生成题目"), enabled = !loopLoading) { generateLitLoop(selectedUnit, true) }
                    AccentButton(tr("提交记录"), litLoopAnswer.isNotBlank()) {
                        val durSec = ((SystemClock.elapsedRealtime() - litLoopStartMs) / 1000L).toInt().coerceAtLeast(1)
                        val unitSnap = selectedUnit
                        val modeSnap = practiceMode
                        val srcSnap = if (litMaterialMode == "custom") "custom_excerpt" else "ai_new_excerpt"
                        val typeSnap = litTaskType
                        val matSnap = litLoopSource.ifBlank { litTaskLabel(litTaskType) }
                        litLoopSavedMsg = tr("已记录到加练日志（不影响结业记录）")
                        scope.launch(Dispatchers.IO) {
                            store.appendUnitPracticeLog(
                                courseId = "literature",
                                unitId = unitSnap,
                                mode = modeSnap,
                                source = srcSnap,
                                score = null,
                                assisted = false,
                                novel = true,
                                taskType = typeSnap,
                                materialRef = matSnap,
                                durationSec = durSec,
                            )
                            withContext(Dispatchers.Main) { onRefresh() }
                        }
                    }
                }
            },
            dismissButton = { PlainButton(tr("关闭")) { showLitLoopDialog = false; loopSeq++; loopLoading = false } },
        )
    }
}

@Composable
private fun Stage0Material(item: JSONObject) {
    val material = item.optString("material")
    val payload = item.optJSONObject("media")?.takeIf { it.optString("type") == "tts" }?.optJSONObject("payload")
    val text = payload?.optString("text").orEmpty()
    if (payload == null || text.isBlank()) {
        if (material.isNotBlank()) SelectionText(material)
        return
    }
    val hidden = payload.optBoolean("hide_text", false)
    CourseEnglishPlayer(text, showText = !hidden, defaultAccent = if (payload.optString("lang") == "en-GB") "GB" else "US")
    // 听写只展示题目提示，不能把音频正文当作材料显示。
    if (material.isNotBlank() && !material.contains(text.trim())) SelectionText(material)
}

@Composable
private fun SelectionText(value: String) {
    androidx.compose.foundation.text.selection.SelectionContainer {
        Text(value, color = LocalOit.current.text, modifier = Modifier.padding(top = 5.dp))
    }
}
