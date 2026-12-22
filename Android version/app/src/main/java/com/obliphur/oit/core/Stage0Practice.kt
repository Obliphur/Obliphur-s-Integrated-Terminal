package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.random.Random

/** Stage 0 训练模式元信息与单元规则化出题/合成/自查工具（与桌面 practice_spec.py 对称）。 */
internal object Stage0Practice {
    data class ModeMeta(
        val id: String,
        val label: String,
        val shortLabel: String,
        val desc: String,
        val recordEvidence: Boolean = true,
        val requiresNovel: Boolean = true,
        val allowHints: Boolean = false,
        val usesAi: Boolean = true,
    )

    data class RangeSpec(
        val clef: String,
        val timeSigs: List<String>,
        val rhRange: IntRange,
        val lhRange: IntRange?,
        val rhythm: String,
        val bpmMin: Int,
        val bpmMax: Int,
        val allowAccidentals: Boolean,
        val allowTwoHands: Boolean,
        val allowSimultaneous: Boolean,
        val allowDotted: Boolean,
        val allowEighth: Boolean,
        val minWords: Int,
    )

    data class ChinglishHit(
        val before: String,
        val after: String,
        val reason: String,
    )

    data class WritingCheckResult(
        val wordCount: Int,
        val minWords: Int,
        val cjkCount: Int,
        val spacingIssues: List<String>,
        val chinglishHits: List<ChinglishHit>,
        val ok: Boolean,
    )

    data class MusicTheoryQuestion(
        val id: String,
        val unitId: String,
        val kind: String, // choice | midi_keys
        val prompt: String,
        val hint: String,
        val options: List<String>,
        val answerIndex: Int,
        val explanation: String,
        val targetMidis: List<Int> = emptyList(),
        val previewNotes: JSONObject? = null,
        val playSequence: List<List<Int>> = emptyList(),
    )

    val DEFAULT_MODES: List<ModeMeta> = listOf(
        ModeMeta("similar", "同类练习", "同类", "锁定当前单元知识点与难度，替换全新素材或题目。"),
        ModeMeta("variant", "变式迁移", "变式", "改变情境、体裁或考查角度，检验迁移能力。"),
        ModeMeta("targeted_weak", "针对补弱", "补弱", "围绕历史错因、薄弱技能与未达标要点定向出题。", allowHints = true),
        ModeMeta("stretch", "难度拔高", "拔高", "在当前单元知识边界内增加复杂度，不越级引入未学概念。"),
        ModeMeta("mixed", "综合串联", "综合", "串联当前单元与已学先修单元的技能进行综合训练。"),
        ModeMeta("delayed_novel", "陌生复测", "陌生复测", "使用全新陌生素材家族检验长期保持。"),
        ModeMeta("revisit", "重温讲解", "重温", "重读概念讲解、示范与正反例对照，不计分。", recordEvidence = false, requiresNovel = false, allowHints = true, usesAi = false),
        ModeMeta("redo", "重做原题", "重做", "重做本单元原题并保留修订历史，不覆盖首次原稿。", requiresNovel = false, allowHints = true, usesAi = false),
    )

    /** 目录与拓展页主展示的 6 个生成/迁移模式胶囊，其余 2 个（重温/重做）在详情或拓展栏可切换。 */
    val PRIMARY_MODE_IDS: List<String> = listOf(
        "similar", "variant", "targeted_weak", "stretch", "mixed", "delayed_novel",
    )

    private val NOTE_NAMES = arrayOf("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
    private val WHITE_PCS = setOf(0, 2, 4, 5, 7, 9, 11)
    private val BLACK_PCS = setOf(1, 3, 6, 8, 10)
    private val C_MAJOR_SCALE = listOf(60, 62, 64, 65, 67, 69, 71, 72)

    private val CHINGLISH_RULES: List<Triple<Regex, String, String>> = listOf(
        Triple(Regex("\\bvery\\s+(?:like|love|enjoy|appreciate|hope|want|miss|agree|dislike|hate|admire|regret|support|recommend)\\b", RegexOption.IGNORE_CASE),
            "really / greatly + 动词", "very 不能直接修饰动词，改用 really 或 greatly。"),
        Triple(Regex("\\bthere\\s+(?:have|has|had|will\\s+have)\\b", RegexOption.IGNORE_CASE),
            "there is / there are", "表达「某处有……」用 there be，不用 there have。"),
        Triple(Regex("\\b(?:because|since)\\b[^.!?;]{2,90}\\bso\\b", RegexOption.IGNORE_CASE),
            "去掉 so（只保留一个连接词）", "because / since 与 so 不能在同一句成对出现。"),
        Triple(Regex("(?:^|[,;]\\s*|\\b)\\b(?:although|though)\\b[^.!?;]{2,90}\\bbut\\b", RegexOption.IGNORE_CASE),
            "去掉 but（只保留一个连接词）", "although / though 与 but 不能在同一句成对出现。"),
        Triple(Regex("\\b(?:suggest(?:s|ed|ing)?|hope(?:s|d|ing)?)\\s+(?:me|him|her|us|them|you)\\s+to\\s+[a-z]+\\b", RegexOption.IGNORE_CASE),
            "suggest/hope (that) sb do", "suggest / hope 不能接 sb to do。"),
        Triple(Regex("\\b(?:am|is|are|was|were)\\s+belong(?:s|ing)?\\s+to\\b", RegexOption.IGNORE_CASE),
            "belong to", "belong to 不与 be 动词连用。"),
        Triple(Regex("\\b(?:advices|informations|equipments|furnitures|homeworks|knowledges|luggages|baggages|softwares|hardwares)\\b", RegexOption.IGNORE_CASE),
            "去掉 -s（用 some / a piece of）", "该词为不可数名词，不能加复数 -s。"),
        Triple(Regex("\\b(?:more\\s+(?:better|worse|easier|faster|cheaper|bigger|smaller|stronger|weaker|happier|simpler|higher|lower)|most\\s+(?:best|worst|biggest|easiest|fastest))\\b", RegexOption.IGNORE_CASE),
            "去掉 more/most", "避免双重比较级或最高级。"),
        Triple(Regex("\\bopen(?:s|ed|ing)?\\s+the\\s+(?:light|lights|lamp|tv|television|computer|ac|air\\s+conditioner|fan|heater|radio|power|switch)\\b", RegexOption.IGNORE_CASE),
            "turn on / switch on", "开启灯或电器用 turn on，不用 open。"),
        Triple(Regex("\\bclose(?:s|ed|ing)?\\s+the\\s+(?:light|lights|lamp|tv|television|computer|ac|air\\s+conditioner|fan|heater|radio|power|switch)\\b", RegexOption.IGNORE_CASE),
            "turn off / switch off", "关闭灯或电器用 turn off，不用 close。"),
        Triple(Regex("\\b(?:big|large)\\s+(?:rain|snow|wind|fog|storm)\\b", RegexOption.IGNORE_CASE),
            "heavy rain/snow/fog 或 strong wind", "雨雪雾大用 heavy，风大用 strong。"),
        Triple(Regex("\\b(?:learn|learns|learned|learning|study|studying|absorb|absorbing)\\s+(?:more\\s+|much\\s+|a\\s+lot\\s+of\\s+)?knowledge\\b", RegexOption.IGNORE_CASE),
            "learn more about / gain insight", "少用 learn knowledge，改用 learn about 或 gain insight。"),
        Triple(Regex("\\baccording\\s+to\\s+(?:my|his|her|our|their|your)\\s+(?:own\\s+)?(?:opinion|view|mind|perspective)\\b", RegexOption.IGNORE_CASE),
            "in my opinion / from my perspective", "表达个人观点不用 according to one's opinion。"),
        Triple(Regex("\\b(?:in|at)\\s+(?:the\\s+)?(?:yesterday|tomorrow|next\\s+week|last\\s+week|every\\s+day)\\b", RegexOption.IGNORE_CASE),
            "去掉多余介词 in/at", "yesterday / tomorrow / next week / last week 前通常不加介词。"),
        Triple(Regex("\\bmake\\s+(?:a\\s+)?progress\\b", RegexOption.IGNORE_CASE),
            "make progress", "progress 为不可数名词，去掉 a。"),
        Triple(Regex("\\b(?:study|work)\\s+hardly\\b", RegexOption.IGNORE_CASE),
            "study / work hard", "hardly 意为「几乎不」，表示努力用 hard。"),
    )

    private val WORD_RE = Regex("[A-Za-z]+(?:'[A-Za-z]+)?")
    private val CJK_RE = Regex("[\\u4e00-\\u9fff]")
    private val PUNCT_GLUE_RE = Regex("[,.;:!?][A-Za-z]")
    private val CN_PUNCT_RE = Regex("[，。！？；：、“”‘’]")
    private val SPACE_BEFORE_PUNCT_RE = Regex("[A-Za-z]\\s+[,.;:!?]")

    private fun midiName(midi: Int): String {
        val pc = ((midi % 12) + 12) % 12
        val oct = (midi / 12) - 1
        return "${NOTE_NAMES[pc]}$oct"
    }

    /** 从 course_stage0.json 读取训练模式清单（缺失时回退本地默认）。 */
    fun modesFromPack(packRoot: JSONObject?): List<ModeMeta> {
        val arr = packRoot?.optJSONArray("practice_modes") ?: return DEFAULT_MODES
        val parsed = buildList {
            repeat(arr.length()) { i ->
                val o = arr.optJSONObject(i) ?: return@repeat
                val id = o.optString("id").trim()
                if (id.isBlank()) return@repeat
                val fallback = DEFAULT_MODES.firstOrNull { it.id == id }
                add(ModeMeta(
                    id = id,
                    label = o.optString("label").ifBlank { fallback?.label ?: id },
                    shortLabel = fallback?.shortLabel ?: o.optString("label").take(4).ifBlank { id },
                    desc = o.optString("desc").ifBlank { fallback?.desc.orEmpty() },
                    recordEvidence = o.optBoolean("record_evidence", fallback?.recordEvidence ?: true),
                    requiresNovel = o.optBoolean("requires_novel_material", fallback?.requiresNovel ?: true),
                    allowHints = o.optBoolean("allow_hints", fallback?.allowHints ?: false),
                    usesAi = o.optBoolean("uses_ai", fallback?.usesAi ?: true),
                ))
            }
        }
        return if (parsed.isNotEmpty()) parsed else DEFAULT_MODES
    }

    fun modeMeta(modeId: String, modes: List<ModeMeta> = DEFAULT_MODES): ModeMeta {
        val key = modeId.trim().lowercase()
        return modes.firstOrNull { it.id == key }
            ?: DEFAULT_MODES.firstOrNull { it.id == key }
            ?: DEFAULT_MODES.first()
    }

    /** 兼容读取 course_stage0.json 的 practice_specs 或直接从 units[unitId] 回退构造。 */
    fun unitPracticeSpec(packRoot: JSONObject?, courseId: String, unitId: String, unitObj: JSONObject): JSONObject {
        val exported = packRoot?.optJSONObject("practice_specs")
            ?.optJSONObject(courseId)
            ?.optJSONObject(unitId)
        if (exported != null && exported.length() > 0) return exported
        val concepts = JSONArray()
        unitObj.optJSONArray("concept_brief")?.let { arr ->
            repeat(minOf(6, arr.length())) { i ->
                val t = arr.optJSONObject(i)?.optString("title")?.trim().orEmpty()
                if (t.isNotBlank()) concepts.put(t)
            }
        }
        val contrast = unitObj.optJSONObject("exemplar_contrast")?.let { ec ->
            val shifts = JSONArray()
            ec.optJSONArray("shifts")?.let { sarr ->
                repeat(minOf(5, sarr.length())) { i ->
                    sarr.optString(i).trim().takeIf { it.isNotBlank() }?.let(shifts::put)
                }
            }
            JSONObject().put("title", ec.optString("title")).put("shifts", shifts)
        } ?: JSONObject()
        val rubricPass = run {
            var pass = ""
            for (field in listOf("independent_tasks", "delayed_retests")) {
                val arr = unitObj.optJSONArray(field) ?: continue
                repeat(arr.length()) { i ->
                    val p = arr.optJSONObject(i)?.optJSONObject("rubric_levels")?.optString("pass")?.trim().orEmpty()
                    if (pass.isBlank() && p.isNotBlank()) pass = p.take(180)
                }
            }
            pass
        }
        val study = unitObj.optInt("study_minutes", unitObj.optInt("estimated_minutes", 35)).coerceAtLeast(15)
        val prac = unitObj.optInt("practice_minutes", defaultPracticeMinutes(courseId, unitId, study))
        return JSONObject()
            .put("course", courseId)
            .put("unit_id", unitId)
            .put("title", unitObj.optString("title", unitId))
            .put("objective", unitObj.optString("objective"))
            .put("skill_ids", unitObj.optJSONArray("skill_ids") ?: JSONArray())
            .put("concept_titles", concepts)
            .put("exemplar_contrast", contrast)
            .put("rubric_summary", JSONObject().put("pass", rubricPass))
            .put("allowed_range", defaultAllowedRangeJson(courseId, unitId))
            .put("study_minutes", study)
            .put("practice_minutes", prac)
    }

    fun defaultPracticeMinutes(courseId: String, unitId: String, studyMinutes: Int): Int {
        val table = when (courseId) {
            "music" -> mapOf(
                "0.1" to 90, "0.2" to 120, "0.3" to 150, "0.4" to 150, "0.5" to 150,
                "0.6" to 180, "0.7" to 150, "0.8" to 180, "0.9" to 180, "0.10" to 240, "0.exam" to 90,
            )
            "literature" -> mapOf(
                "0.1" to 60, "0.2" to 60, "0.3" to 75, "0.4" to 75, "0.5" to 75,
                "0.6" to 90, "0.7" to 90, "0.8" to 105, "0.exam" to 60,
            )
            "english" -> mapOf(
                "0.1" to 60, "0.2" to 60, "0.3" to 60, "0.4" to 75, "0.5" to 60,
                "0.6" to 75, "0.7" to 75, "0.8" to 75, "0.9" to 90, "0.10" to 75, "0.exam" to 60,
            )
            else -> emptyMap()
        }
        return table[unitId] ?: (((studyMinutes * (if (courseId == "music") 3.2 else 2.0)) / 15.0).roundToInt() * 15).coerceAtLeast(30)
    }

    /** 格式化单元首学时长与练熟建议时长（例：首学 35m · 练熟约 2.5h）。 */
    fun formatUnitDuration(unitObj: JSONObject, specObj: JSONObject? = null): String {
        val study = (specObj?.optInt("study_minutes", 0)?.takeIf { it > 0 }
            ?: unitObj.optInt("study_minutes", 0).takeIf { it > 0 }
            ?: unitObj.optInt("estimated_minutes", 0)).coerceAtLeast(0)
        val prac = (specObj?.optInt("practice_minutes", 0)?.takeIf { it > 0 }
            ?: unitObj.optInt("practice_minutes", 0)).coerceAtLeast(0)
        if (study <= 0 && prac <= 0) return ""
        fun fmtMin(m: Int): String {
            if (m < 60) return "${m}m"
            val h = m / 60.0
            val text = if (abs(h - h.roundToInt()) < 0.05) "${h.roundToInt()}h" else String.format("%.1fh", h)
            return text
        }
        return when {
            study > 0 && prac > 0 -> "首学 ${study}m · 练熟约 ${fmtMin(prac)}"
            study > 0 -> "首学 ${study}m"
            else -> "练熟约 ${fmtMin(prac)}"
        }
    }

    fun defaultRangeSpec(courseId: String, unitId: String): RangeSpec = when (courseId) {
        "music" -> when (unitId) {
            "0.1" -> RangeSpec("treble", listOf("4/4"), 60..67, null, "basic", 54, 66, false, false, false, false, false, 0)
            "0.2" -> RangeSpec("treble", listOf("4/4"), 60..67, null, "basic", 58, 72, false, false, false, false, false, 0)
            "0.3" -> RangeSpec("treble", listOf("4/4"), 60..79, null, "basic", 60, 72, false, false, false, false, false, 0)
            "0.4" -> RangeSpec("treble", listOf("2/4", "3/4", "4/4"), 60..76, null, "eighth", 60, 76, false, false, false, false, true, 0)
            "0.5" -> RangeSpec("grand", listOf("4/4", "3/4"), 60..74, 48..60, "basic", 60, 74, false, true, false, false, false, 0)
            "0.6" -> RangeSpec("grand", listOf("4/4"), 60..74, 48..60, "basic", 58, 72, true, true, false, false, false, 0)
            "0.7" -> RangeSpec("grand", listOf("3/4", "4/4"), 60..76, 48..60, "dotted", 60, 76, true, true, true, true, true, 0)
            "0.8" -> RangeSpec("grand", listOf("4/4"), 60..76, 48..60, "basic", 60, 74, true, true, true, false, false, 0)
            "0.9" -> RangeSpec("grand", listOf("4/4", "3/4"), 60..76, 48..60, "basic", 60, 74, true, true, true, false, false, 0)
            "0.10" -> RangeSpec("grand", listOf("3/4", "4/4"), 60..76, 48..60, "eighth", 62, 78, true, true, true, false, true, 0)
            else -> RangeSpec("grand", listOf("3/4", "4/4"), 60..76, 48..60, "dotted", 62, 76, true, true, true, true, true, 0)
        }
        "english" -> RangeSpec("treble", listOf("4/4"), 60..72, null, "basic", 60, 72, false, false, false, false, false, if (unitId == "0.exam") 45 else 35)
        else -> RangeSpec("treble", listOf("4/4"), 60..72, null, "basic", 60, 72, false, false, false, false, false, 0)
    }

    private fun defaultAllowedRangeJson(courseId: String, unitId: String): JSONObject {
        val r = defaultRangeSpec(courseId, unitId)
        return if (courseId == "music") {
            val forbid = JSONArray().apply {
                if (!r.allowAccidentals) put("accidentals")
                if (!r.allowEighth) put("eighth")
                if (!r.allowDotted) put("dotted")
                if (!r.allowTwoHands) put("two_hands")
                if (!r.allowSimultaneous) put("simultaneous_two_hands")
            }
            JSONObject()
                .put("clef", r.clef)
                .put("time_sigs", JSONArray(r.timeSigs))
                .put("key", "C_maj")
                .put("rh_range", JSONArray(listOf(r.rhRange.first, r.rhRange.last)))
                .put("lh_range", if (r.lhRange != null) JSONArray(listOf(r.lhRange.first, r.lhRange.last)) else JSONArray())
                .put("rhythm", r.rhythm)
                .put("bpm", JSONArray(listOf(r.bpmMin, r.bpmMax)))
                .put("forbid", forbid)
        } else if (courseId == "english") {
            JSONObject().put("cefr", "A2-B1").put("min_words", r.minWords)
        } else {
            JSONObject().put("length_chars", JSONArray(listOf(220, 420)))
        }
    }

    /** 从 spec 的 allowed_range 与单元默认值解析出安全的音乐边界约束。 */
    fun resolveMusicRange(spec: JSONObject?, unitId: String): RangeSpec {
        val base = defaultRangeSpec("music", unitId)
        val ar = spec?.optJSONObject("allowed_range") ?: return base
        val forbid = ar.optJSONArray("forbid")?.strings()?.toSet().orEmpty()
        val rhArr = ar.optJSONArray("rh_range")
        val rhRange = if (rhArr != null && rhArr.length() >= 2) {
            val lo = rhArr.optInt(0, base.rhRange.first).coerceIn(48, 84)
            val hi = rhArr.optInt(1, base.rhRange.last).coerceIn(lo, 88)
            lo..hi
        } else base.rhRange
        val lhArr = ar.optJSONArray("lh_range")
        val lhRange = if (lhArr != null && lhArr.length() >= 2) {
            val lo = lhArr.optInt(0, 48).coerceIn(36, 64)
            val hi = lhArr.optInt(1, 60).coerceIn(lo, 67)
            lo..hi
        } else if ("two_hands" in forbid || "bass_clef" in forbid) null else base.lhRange
        val tsList = ar.optJSONArray("time_sigs")?.strings()?.filter { it in setOf("2/4", "3/4", "4/4") }.orEmpty()
            .ifEmpty { base.timeSigs }
        val bpmArr = ar.optJSONArray("bpm")
        val bpmMin = if (bpmArr != null && bpmArr.length() >= 1) bpmArr.optInt(0, base.bpmMin).coerceIn(45, 110) else base.bpmMin
        val bpmMax = if (bpmArr != null && bpmArr.length() >= 2) bpmArr.optInt(1, base.bpmMax).coerceIn(bpmMin, 120) else base.bpmMax
        val clef = ar.optString("clef").takeIf { it in setOf("treble", "bass", "grand") } ?: base.clef
        val rhythm = ar.optString("rhythm").takeIf { it in setOf("basic", "eighth", "dotted") } ?: base.rhythm
        return RangeSpec(
            clef = clef,
            timeSigs = tsList,
            rhRange = rhRange,
            lhRange = lhRange,
            rhythm = rhythm,
            bpmMin = bpmMin,
            bpmMax = bpmMax,
            allowAccidentals = "accidentals" !in forbid && base.allowAccidentals,
            allowTwoHands = "two_hands" !in forbid && lhRange != null,
            allowSimultaneous = "simultaneous_two_hands" !in forbid && "two_hands" !in forbid && lhRange != null && base.allowSimultaneous,
            allowDotted = "dotted" !in forbid && (rhythm == "dotted" || base.allowDotted),
            allowEighth = "eighth" !in forbid && (rhythm in setOf("eighth", "dotted") || base.allowEighth),
            minWords = 0,
        )
    }

    /** 组装三科通用的 Stage 0 AI Prompt 上下文，自动注入单元教学目标、技能、对照跃迁、合格线、白名单与薄弱标签。 */
    fun buildStage0PromptContext(
        courseId: String,
        unitId: String,
        unitObj: JSONObject,
        practiceMode: String,
        weakTags: List<String> = emptyList(),
        packRoot: JSONObject? = null,
        modes: List<ModeMeta> = DEFAULT_MODES,
    ): String {
        val spec = unitPracticeSpec(packRoot, courseId, unitId, unitObj)
        val pm = modeMeta(practiceMode, modes)
        val lines = mutableListOf<String>()
        val title = spec.optString("title").ifBlank { unitObj.optString("title", unitId) }
        val objective = spec.optString("objective").ifBlank { unitObj.optString("objective") }
        val skills = spec.optJSONArray("skill_ids")?.strings().orEmpty()
        lines += "课程：$courseId | 单元：$unitId · $title"
        if (objective.isNotBlank()) lines += "教学目标：$objective"
        lines += "核心技能：${skills.joinToString(", ").ifBlank { "按当前单元目标" }}"
        lines += "训练模式：${pm.id}（${pm.label}）— ${pm.desc}"

        val concepts = spec.optJSONArray("concept_titles")?.strings().orEmpty()
        if (concepts.isNotEmpty()) lines += "核心概念要点：${concepts.joinToString("；")}"

        val shifts = spec.optJSONObject("exemplar_contrast")?.optJSONArray("shifts")?.strings().orEmpty()
        if (shifts.isNotEmpty()) lines += "达标跃迁要点：${shifts.joinToString("；")}"

        val rubricPass = spec.optJSONObject("rubric_summary")?.optString("pass").orEmpty()
        if (rubricPass.isNotBlank()) lines += "合格线：$rubricPass"

        val ar = spec.optJSONObject("allowed_range")
        if (ar != null && ar.length() > 0) {
            lines += "知识边界白名单：${ar}"
        }
        when (pm.id) {
            "stretch" -> lines += "难度约束：提高材料复杂度或推理深度，但严禁越级引入本单元尚未教授的全新核心概念。"
            "mixed" -> lines += "综合串联约束：在当前单元主线中自然串联已学先修单元技能。"
            "targeted_weak" -> lines += "定向补弱重点：${weakTags.take(6).joinToString("；").ifBlank { "围绕本单元高频易错点出题" }}"
            "delayed_novel" -> lines += "陌生复测约束：必须使用全新情境与素材家族，检验长期保持与迁移。"
        }
        if (weakTags.isNotEmpty() && pm.id != "targeted_weak") {
            lines += "学习者近期薄弱标签参考：${weakTags.take(6).joinToString("；")}"
        }
        return lines.joinToString("\n")
    }

    /** 英语写作本地自查：词数、中文比例、标点粘连/中式标点与常见 Chinglish。 */
    fun checkEnglishWriting(draft: String, minWords: Int): WritingCheckResult {
        val text = draft.trim()
        val words = WORD_RE.findAll(text).map { it.value }.toList()
        val cjk = CJK_RE.findAll(text).count()
        val spacing = mutableListOf<String>()
        if (PUNCT_GLUE_RE.containsMatchIn(text)) spacing += "英文标点后缺少空格（如 word,next -> word, next）"
        if (SPACE_BEFORE_PUNCT_RE.containsMatchIn(text)) spacing += "标点前不应有多余空格（如 word , -> word,）"
        if (CN_PUNCT_RE.containsMatchIn(text)) spacing += "检测到中文标点，请改为英文半角标点"
        val hits = mutableListOf<ChinglishHit>()
        val sents = text.split(Regex("[.!?;；。\n]+")).map { it.trim() }.filter { it.isNotBlank() }
        val seen = mutableSetOf<String>()
        for (sent in sents) {
            for ((re, after, reason) in CHINGLISH_RULES) {
                val key = re.pattern
                if (key in seen) continue
                val m = re.find(sent)
                if (m != null) {
                    seen += key
                    hits += ChinglishHit(m.value, after, reason)
                    if (hits.size >= 5) break
                }
            }
            if (hits.size >= 5) break
        }
        val ok = words.size >= minWords && !(cjk > 10 && cjk > words.size) && spacing.isEmpty() && hits.isEmpty()
        return WritingCheckResult(words.size, minWords, cjk, spacing, hits, ok)
    }

    private fun scalePool(range: IntRange, allowAccidentals: Boolean): List<Int> =
        range.filter { m -> allowAccidentals || (((m % 12) + 12) % 12) in WHITE_PCS }
            .ifEmpty { listOf(range.first) }

    private fun rhythmBar(rng: Random, beatsPerBar: Int, mode: String, allowEighth: Boolean, allowDotted: Boolean): List<Double> {
        val basic4 = listOf(listOf(1.0, 1.0, 1.0, 1.0), listOf(1.0, 1.0, 2.0), listOf(2.0, 1.0, 1.0), listOf(2.0, 2.0))
        val eighth4 = listOf(listOf(1.0, 0.5, 0.5, 1.0, 1.0), listOf(0.5, 0.5, 1.0, 2.0), listOf(1.0, 1.0, 0.5, 0.5, 1.0))
        val dotted4 = listOf(listOf(1.5, 0.5, 1.0, 1.0), listOf(1.0, 1.5, 0.5, 1.0), listOf(1.5, 0.5, 2.0))
        val basic3 = listOf(listOf(1.0, 1.0, 1.0), listOf(2.0, 1.0), listOf(1.0, 2.0))
        val eighth3 = listOf(listOf(1.0, 0.5, 0.5, 1.0), listOf(0.5, 0.5, 1.0, 1.0))
        val dotted3 = listOf(listOf(1.5, 0.5, 1.0), listOf(1.5, 1.5))
        val basic2 = listOf(listOf(1.0, 1.0), listOf(2.0))
        val eighth2 = listOf(listOf(0.5, 0.5, 1.0), listOf(1.0, 0.5, 0.5))
        return when (beatsPerBar) {
            2 -> if (allowEighth && mode in setOf("eighth", "dotted")) eighth2.random(rng) else basic2.random(rng)
            3 -> when {
                allowDotted && mode == "dotted" -> (dotted3 + basic3).random(rng)
                allowEighth && mode == "eighth" -> (eighth3 + basic3).random(rng)
                else -> basic3.random(rng)
            }
            else -> when {
                allowDotted && mode == "dotted" -> (dotted4 + basic4).random(rng)
                allowEighth && mode == "eighth" -> (eighth4 + basic4).random(rng)
                else -> basic4.random(rng)
            }
        }
    }

    /** 按单元 0.1..0.10 知识边界与可选 AI 设计单钳制合成视奏乐谱。 */
    fun generateUnitSightReading(
        unitId: String,
        spec: JSONObject? = null,
        designSheet: JSONObject? = null,
        seed: Long = System.nanoTime(),
    ): JSONObject {
        val rng = Random(seed)
        val range = resolveMusicRange(spec, unitId)
        val reqTimeSig = designSheet?.optString("time_sig").orEmpty()
        val timeSig = if (reqTimeSig in range.timeSigs) reqTimeSig else range.timeSigs.random(rng)
        val beatsPerBar = timeSig.substringBefore('/').toIntOrNull()?.coerceIn(2, 4) ?: 4
        val reqBpm = designSheet?.optInt("bpm", 0) ?: 0
        val bpm = if (reqBpm > 0) reqBpm.coerceIn(range.bpmMin, range.bpmMax)
            else rng.nextInt(range.bpmMin, range.bpmMax + 1)
        val reqRhythm = designSheet?.optString("rhythm_focus").orEmpty().lowercase()
        val rhythmMode = when {
            reqRhythm.contains("dot") && range.allowDotted -> "dotted"
            reqRhythm.contains("eight") && range.allowEighth -> "eighth"
            else -> range.rhythm
        }
        val rhPool = scalePool(range.rhRange, range.allowAccidentals && rng.nextInt(100) < 35)
        val lhPool = range.lhRange?.let { scalePool(it, false) }
        val numBars = if (beatsPerBar == 2) 4 else 4
        val notes = JSONArray()
        var beat = 0.0
        var rhIdx = 0
        var lhIdx = (lhPool?.size ?: 1) / 2
        val fingerMap = mapOf(60 to 1, 62 to 2, 64 to 3, 65 to 4, 67 to 5)

        for (bi in 0 until numBars) {
            val isLast = bi == numBars - 1
            val barDurs = if (isLast) {
                if (beatsPerBar == 4) listOf(2.0, 2.0) else listOf(beatsPerBar.toDouble())
            } else {
                rhythmBar(rng, beatsPerBar, rhythmMode, range.allowEighth, range.allowDotted)
            }
            if (range.allowTwoHands && lhPool != null) {
                if (range.allowSimultaneous) {
                    val bassRoots = listOf(48, 53, 55, 48).filter { it in (range.lhRange ?: 48..60) }
                        .ifEmpty { lhPool }
                    val root = if (isLast) bassRoots.first() else bassRoots[bi % bassRoots.size]
                    notes.put(JSONObject().put("midi", root).put("beat", beat).put("dur", beatsPerBar.toDouble()).put("hand", "L"))
                    var cur = beat
                    for ((di, d) in barDurs.withIndex()) {
                        if (isLast && di == barDurs.lastIndex) {
                            val tonic = rhPool.minByOrNull { abs(it - 60) } ?: 60
                            notes.put(JSONObject().put("midi", tonic).put("beat", cur).put("dur", d).put("hand", "R"))
                        } else {
                            rhIdx = (rhIdx + rng.nextInt(-2, 3)).coerceIn(0, rhPool.lastIndex)
                            notes.put(JSONObject().put("midi", rhPool[rhIdx]).put("beat", cur).put("dur", d).put("hand", "R"))
                        }
                        cur += d
                    }
                    beat += beatsPerBar
                } else {
                    // 0.5 交替对话：不要求双手同时按下
                    val useRight = bi % 2 == 0
                    val pool = if (useRight) rhPool else lhPool
                    var idx = if (useRight) rhIdx else lhIdx
                    var cur = beat
                    for ((di, d) in barDurs.withIndex()) {
                        idx = if (isLast && di == barDurs.lastIndex) {
                            pool.indices.minByOrNull { abs(pool[it] - (if (useRight) 60 else 48)) } ?: 0
                        } else {
                            (idx + rng.nextInt(-2, 3)).coerceIn(0, pool.lastIndex)
                        }
                        notes.put(JSONObject().put("midi", pool[idx]).put("beat", cur).put("dur", d).put("hand", if (useRight) "R" else "L"))
                        cur += d
                    }
                    if (useRight) rhIdx = idx else lhIdx = idx
                    beat += beatsPerBar
                }
            } else {
                var cur = beat
                for ((di, d) in barDurs.withIndex()) {
                    rhIdx = if (isLast && di == barDurs.lastIndex) {
                        rhPool.indices.minByOrNull { abs(rhPool[it] - 60) } ?: 0
                    } else {
                        (rhIdx + rng.nextInt(-2, 3)).coerceIn(0, rhPool.lastIndex)
                    }
                    val midi = rhPool[rhIdx]
                    val obj = JSONObject().put("midi", midi).put("beat", cur).put("dur", d).put("hand", "R")
                    if (unitId == "0.1" && fingerMap.containsKey(midi)) obj.put("finger", fingerMap[midi])
                    notes.put(obj)
                    cur += d
                }
                beat += beatsPerBar
            }
        }
        val mood = designSheet?.optString("mood")?.trim().orEmpty()
        val label = buildString {
            append("$unitId 视奏")
            if (mood.isNotBlank()) append(" · $mood")
            append("（$timeSig · $bpm BPM）")
        }
        val out = JSONObject()
            .put("title", label)
            .put("time_sig", timeSig)
            .put("clef", range.clef)
            .put("target_bpm", bpm)
            .put("notes", notes)
        if (designSheet != null) {
            out.put("design_sheet", designSheet)
        }
        return out
    }

    /** 按单元 0.1..0.10 动态生成 5 道乐理与练耳循环练习题（含简谱/五线谱预览与可播放序列）。 */
    fun generateMusicTheoryDrill(unitId: String, count: Int = 5, seed: Long = System.nanoTime()): List<MusicTheoryQuestion> {
        val rng = Random(seed)
        return List(count.coerceAtLeast(1)) { i -> buildTheoryQuestion(unitId, i, rng) }
    }

    private fun singleNoteScore(midi: Int, clef: String, hand: String = if (clef == "bass") "L" else "R"): JSONObject =
        JSONObject().put("payload", JSONObject()
            .put("time_sig", "4/4").put("clef", clef).put("bpm", 60)
            .put("notes", JSONArray().put(JSONObject().put("midi", midi).put("beat", 0.0).put("dur", 4.0).put("hand", hand))))

    private fun buildTheoryQuestion(unitId: String, idx: Int, rng: Random): MusicTheoryQuestion {
        val id = "mt_${unitId}_${idx}_${rng.nextInt(1000, 9999)}"
        return when (unitId) {
            "0.1" -> {
                val map = listOf(60 to "1 指 (C4)", 62 to "2 指 (D4)", 64 to "3 指 (E4)", 65 to "4 指 (F4)", 67 to "5 指 (G4)")
                val target = map.random(rng)
                val choices = map.map { it.second }.shuffled(rng)
                MusicTheoryQuestion(id, unitId, "choice",
                    "右手五指位下，听到/看到的琴键 ${midiName(target.first)} 对应哪个指法？",
                    "两个黑键左侧是 C4（1 指），依次向右 2-3-4-5。",
                    choices, choices.indexOf(target.second),
                    "${midiName(target.first)} 在右手 C4–G4 五指位对应 ${target.second}。",
                    targetMidis = listOf(target.first),
                    previewNotes = singleNoteScore(target.first, "treble", "R"),
                    playSequence = listOf(listOf(target.first)))
            }
            "0.2" -> {
                val bank = listOf(
                    Triple("在 4/4 拍中，一个二分音符占几拍？", listOf("1 拍", "2 拍", "3 拍", "4 拍"), 1),
                    Triple("在 4/4 拍中，一个全音符占几拍？", listOf("1 拍", "2 拍", "3 拍", "4 拍"), 3),
                    Triple("两个四分音符加一个二分音符，一共几拍？", listOf("2 拍", "3 拍", "4 拍", "5 拍"), 2),
                    Triple("四分休止符表示需要静音几拍？", listOf("半拍", "1 拍", "2 拍", "4 拍"), 1),
                )
                val (p, opts, ans) = bank.random(rng)
                MusicTheoryQuestion(id, unitId, "choice", p, "先稳住每拍均匀滴答，再数音符持续拍数。",
                    opts, ans, "正确答案是「${opts[ans]}」。", playSequence = listOf(listOf(64), listOf(64)))
            }
            "0.3" -> {
                val pool = listOf(60, 62, 64, 65, 67, 69, 71, 72, 74, 76, 79)
                val target = pool.random(rng)
                val dist = (pool - target).shuffled(rng).take(3)
                val opts = (dist + target).sorted().map(::midiName)
                MusicTheoryQuestion(id, unitId, "choice", "看高音谱表（并可试听），这个音是哪个音名？",
                    "锚点：下加一线 C4，第二线 G4，第三间 C5。",
                    opts, opts.indexOf(midiName(target)),
                    "该音为 ${midiName(target)}。",
                    targetMidis = listOf(target),
                    previewNotes = singleNoteScore(target, "treble", "R"),
                    playSequence = listOf(listOf(target)))
            }
            "0.4" -> {
                val bank = listOf(
                    Triple("在 3/4 拍中，每小节强弱规律通常是？", listOf("强-弱", "强-弱-弱", "强-弱-次强-弱", "弱-强-弱"), 1),
                    Triple("一对相连的八分音符（ti-ti）合计占几拍？", listOf("半拍", "1 拍", "1.5 拍", "2 拍"), 1),
                    Triple("乐谱上的 staccato（断奏圆点）应当怎么弹？", listOf("连贯粘连", "短促有弹性", "越弹越慢", "踩住延音踏板"), 1),
                    Triple("在 2/4 拍中，每小节共有几拍（以四分音符为一拍）？", listOf("1 拍", "2 拍", "3 拍", "4 拍"), 1),
                )
                val (p, opts, ans) = bank.random(rng)
                MusicTheoryQuestion(id, unitId, "choice", p, "拍号分子表示每小节拍数，分母 4 表示四分音符为一拍。",
                    opts, ans, "正确答案是「${opts[ans]}」。", playSequence = listOf(listOf(67), listOf(64), listOf(64)))
            }
            "0.5" -> {
                val pool = listOf(48, 50, 52, 53, 55, 57, 59, 60)
                val target = pool.random(rng)
                val opts = ((pool - target).shuffled(rng).take(3) + target).sorted().map(::midiName)
                MusicTheoryQuestion(id, unitId, "choice", "看低音谱表（并可试听），这个音是哪个音名？",
                    "锚点：第二间 C3，第四线 F3，上加一线 C4。",
                    opts, opts.indexOf(midiName(target)),
                    "该音在低音谱表上为 ${midiName(target)}。",
                    targetMidis = listOf(target),
                    previewNotes = singleNoteScore(target, "bass", "L"),
                    playSequence = listOf(listOf(target)))
            }
            "0.6" -> {
                if (idx % 2 == 0) {
                    val bank = listOf(
                        Triple("E 和 F 之间相距多少？", listOf("半音", "全音", "小三度", "纯四度"), 0),
                        Triple("E# 的等音异名（同一琴键）是？", listOf("Eb", "F", "F#", "G"), 1),
                        Triple("Cb 的等音异名（同一琴键）是？", listOf("B", "C", "C#", "Bb"), 0),
                        Triple("C 大调自然音阶的相邻音程结构是？", listOf("全全全半全全半", "全全半全全全半", "全半全全半全全", "半全全半全全全"), 1),
                    )
                    val (p, opts, ans) = bank.random(rng)
                    MusicTheoryQuestion(id, unitId, "choice", p, "记住琴键上 E-F、B-C 之间没有黑键，天然是半音。",
                        opts, ans, "正确答案是「${opts[ans]}」。", playSequence = listOf(listOf(64), listOf(65)))
                } else {
                    val root = listOf(60, 62, 64, 65, 67).random(rng)
                    val isWhole = rng.nextBoolean()
                    val upper = root + if (isWhole) 2 else 1
                    val opts = listOf("半音 (1 个半音)", "全音 (2 个半音)")
                    MusicTheoryQuestion(id, unitId, "choice", "试听两个连续音，它们相距半音还是全音？",
                        "半音贴得更紧，全音之间隔着一个键。",
                        opts, if (isWhole) 1 else 0,
                        "${midiName(root)} → ${midiName(upper)} 相距 ${if (isWhole) "全音" else "半音"}。",
                        playSequence = listOf(listOf(root), listOf(upper)))
                }
            }
            "0.7" -> {
                val bank = listOf(
                    Triple("在 4/4 拍中，一个附点四分音符占几拍？", listOf("1 拍", "1.25 拍", "1.5 拍", "2 拍"), 2),
                    Triple("一个附点二分音符占几拍？", listOf("2 拍", "2.5 拍", "3 拍", "4 拍"), 2),
                    Triple("力度记号 mf 表示什么意思？", listOf("很弱", "中弱", "中强", "很强"), 2),
                    Triple("看到 crescendo（<）记号时应如何处理？", listOf("渐弱", "渐强", "渐快", "停顿"), 1),
                )
                val (p, opts, ans) = bank.random(rng)
                MusicTheoryQuestion(id, unitId, "choice", p, "附点延长原音符自身时值的一半。",
                    opts, ans, "正确答案是「${opts[ans]}」。")
            }
            "0.8" -> {
                val intervals = listOf(
                    1 to "小二度 (m2)", 2 to "大二度 (M2)", 3 to "小三度 (m3)",
                    4 to "大三度 (M3)", 5 to "纯四度 (P4)", 7 to "纯五度 (P5)",
                )
                val root = listOf(60, 62, 64, 65, 67).random(rng)
                val target = intervals.random(rng)
                val upper = root + target.first
                val opts = (intervals.filter { it.first != target.first }.shuffled(rng).take(3) + target)
                    .sortedBy { it.first }.map { it.second }
                MusicTheoryQuestion(id, unitId, "choice", "试听并判断音程（${midiName(root)} → ${midiName(upper)}）属于哪一种？",
                    "m3 偏暗柔和，M3 明亮温暖，P4 像号角起头，P5 空旷稳定。",
                    opts, opts.indexOf(target.second),
                    "${midiName(root)} 到 ${midiName(upper)} 为 ${target.first} 个半音，即 ${target.second}。",
                    playSequence = listOf(listOf(root), listOf(upper), listOf(root, upper)))
            }
            "0.9" -> {
                val isMajor = rng.nextBoolean()
                val roots = listOf(60 to "C", 65 to "F", 67 to "G", 62 to "D", 69 to "A")
                val (root, name) = roots.random(rng)
                val chord = listOf(root, root + (if (isMajor) 4 else 3), root + 7)
                val opts = listOf("大三和弦 (明亮稳定)", "小三和弦 (柔和偏暗)")
                MusicTheoryQuestion(id, unitId, "choice", "试听以 $name 为根音的三和弦，判断它是大三还是小三和弦？",
                    "大三和弦结构为 4+3 半音，小三和弦为 3+4 半音。",
                    opts, if (isMajor) 0 else 1,
                    "该和弦为 ${name}${if (isMajor) "" else "m"}（${chord.joinToString("-") { midiName(it) }}）。",
                    playSequence = listOf(chord, listOf(chord[0]), listOf(chord[1]), listOf(chord[2])))
            }
            else -> {
                val bank = listOf(
                    Triple("双手合奏练习时，首要盯紧的垂直对齐点是？", listOf("每小节第 1 拍共同落点", "最后一拍", "只看右手最高音", "踏板记号"), 0),
                    Triple("旋律声部与左手伴奏同时弹奏时，推荐的声部平衡是？", listOf("左手盖过右手", "右手旋律略突出、左手轻稳托底", "双手越重越好", "只留左手"), 1),
                    Triple("双手一合起来就卡顿时，最有效的修正步骤是？", listOf("加速冲过去", "降速分拍对齐重音后再提速", "直接跳下一首", "闭眼乱弹"), 1),
                )
                val (p, opts, ans) = bank.random(rng)
                MusicTheoryQuestion(id, unitId, "choice", p, "先慢速保证第 1 拍垂直对齐，再微调左右手触键力度。",
                    opts, ans, "正确答案是「${opts[ans]}」。", playSequence = listOf(listOf(48, 64), listOf(55, 67)))
            }
        }
    }
}
