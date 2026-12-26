package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.roundToLong
import kotlin.math.sqrt

/**
 * 自适应教学策略库、策略选择、探索、五维综合评估与防震荡切换（纯本地计算，0 模型调用），
 * 与桌面 course/teaching_policy.py 口径一致。
 */
internal object TeachingPolicy {
    const val STRATEGY_VERSION = 2
    const val MIN_SAMPLES_L1 = 5
    const val MIN_SAMPLES_L3 = 12
    const val MIN_SCORE_MARGIN = 10.0
    const val COOLDOWN_OBS = 5
    const val ROLLBACK_MIN_OBS = 3

    data class StrategySpec(
        val id: String,
        val code: String,
        val label: String,
        val courses: Set<String>,
        val stages: Set<String>,
        val knowledgeTypes: Set<String>,
        val desc: String,
        val instruction: String,
        val hintOrder: String,
        val avoidWhen: String,
        val doneWhen: String,
        val verifyWay: String,
        val version: Int = STRATEGY_VERSION,
    )

    val specs: Map<String, StrategySpec> = linkedMapOf(
        "counterexample_first" to StrategySpec(
            "counterexample_first", "S01", "反例与对照辨析",
            emptySet(),
            setOf("lesson", "tutoring", "practice", "diagnosis"),
            setOf("concept", "discrimination", "recurring_error"),
            "用易错反例或易混概念并列对照，划清定义边界与判别条件。",
            "先抛出 1 个容易混淆的反例，或与最易混概念并列对照，点出相同点、本质差异与适用边界。",
            "反例或并列对比 → 差异判据 → 精确定义与边界",
            "纯机械计算或孤立且尚无对比对象的基础符号",
            "学生能准确区分正反例或易混情境并说出关键判据",
            "混排边界变形或易混情境让学生独立辨认",
        ),
        "visual_model_first" to StrategySpec(
            "visual_model_first", "S02", "直观与情境建模",
            emptySet(),
            setOf("lesson", "tutoring", "practice"),
            setOf("visual", "concept", "theorem", "synthesis"),
            "先从图像、结构或真实情境抽出核心模型，再过渡到符号推导。",
            "先用图像/结构示意图或贴近实际的简要情境建立直观模型，抓出关键变量与变化关系，再过渡到符号或分析框架。",
            "直观图像/情境 → 关键量与定性关系 → 抽象模型或推导",
            "仅需修正单一符号化简细节",
            "学生能说出定性趋势并列出核心关系或简化模型",
            "换参数或陌生背景的同构情境独立预判与建模",
        ),
        "free_output_first" to StrategySpec(
            "free_output_first", "S03", "先尝试后诊断纠错",
            emptySet(),
            setOf("lesson", "tutoring", "practice", "diagnosis"),
            setOf("expression", "synthesis", "calculation", "recurring_error", "consolidation"),
            "先让学生独立尝试、自由表达或简要复述，再顺着首个错误分叉点集中纠错。",
            "若学生尚未作答，先让其独立尝试、完整表达或用 2–4 句简要复述思路；再顺着其实际步骤定位首个分叉点或共性问题，只针对真实缺口集中纠错补讲。",
            "独立首答/表达/复述 → 定位首个分叉或缺口 → 针对性纠错修正",
            "零基础初次接触且完全无法起笔",
            "学生完成产出、定位错误分叉并修正核心步骤",
            "换话题或诱发同一错因的变式小题独立完成",
        ),
        "worked_example" to StrategySpec(
            "worked_example", "S04", "例题拆解与迁移",
            emptySet(),
            setOf("lesson", "tutoring", "practice"),
            setOf("calculation", "synthesis", "concept"),
            "示范完整思考路径并标注关键决策点，再给变式独立完成。",
            "先示范一道典型例题的完整思考路径并明确标注每步决策理由，再引导学生迁移到结构相近的新题。",
            "关键决策点 → 完整示范 → 变式独立尝试",
            "学生已熟练掌握基础套路且需要高阶开放探究",
            "学生能独立复现关键决策步并完成变式题",
            "结构相近但表面情境不同的独立变式题",
        ),
        "scaffolded" to StrategySpec(
            "scaffolded", "S05", "分步引导与追问",
            emptySet(),
            setOf("lesson", "tutoring", "practice", "diagnosis"),
            setOf("calculation", "synthesis", "concept", "discrimination", "recurring_error"),
            "将复杂问题拆成小台阶并配合聚焦追问，逐步撤除提示直至独立求解。",
            "把任务拆成 2–3 个小台阶，每次只给 1 个聚焦的小提示或追问，引导学生自己检视前提并推出下一步，逐步撤除提示直到独立收尾。",
            "拆解子目标 → 单点追问/最小提示 → 撤除提示独立完成",
            "学生已掌握套路仅需快速核对或需要速记硬性事实",
            "学生能自己说出关键推导理由并在无提示下完成同类步骤",
            "去掉分步提示后完成一道同类独立小题",
        ),
        "first_principles" to StrategySpec(
            "first_principles", "S06", "第一性原理推导",
            setOf("oep", "physics", "chemistry", "biology", "music"),
            setOf("lesson", "tutoring"),
            setOf("theorem", "concept"),
            "回到最基本的定义、守恒律或公理出发，重建结论来源与适用前提。",
            "不要要求学生死记公式结论，先回到最基本的定义、公理或守恒关系，带学生从源头推出结论及其成立前提。",
            "基本公理/定义 → 必要条件 → 推导主结论",
            "只需速记规范术语或纯写作语感训练",
            "学生能简述结论依赖的核心前提与推导主线",
            "改变某个前提条件让学生判断结论如何变化",
        ),
    )

    private val defaultByCourseType = mapOf(
        ("oep" to "concept") to "counterexample_first",
        ("oep" to "discrimination") to "counterexample_first",
        ("oep" to "visual") to "visual_model_first",
        ("oep" to "theorem") to "first_principles",
        ("oep" to "calculation") to "worked_example",
        ("oep" to "synthesis") to "scaffolded",
        ("oep" to "recurring_error") to "free_output_first",
        ("oep" to "consolidation") to "free_output_first",
        ("physics" to "visual") to "visual_model_first",
        ("physics" to "theorem") to "first_principles",
        ("physics" to "synthesis") to "visual_model_first",
        ("chemistry" to "concept") to "counterexample_first",
        ("chemistry" to "visual") to "visual_model_first",
        ("biology" to "concept") to "counterexample_first",
        ("biology" to "synthesis") to "visual_model_first",
        ("chinese" to "expression") to "free_output_first",
        ("literature" to "expression") to "free_output_first",
        ("english" to "expression") to "free_output_first",
        ("gk_english" to "expression") to "free_output_first",
        ("music" to "visual") to "visual_model_first",
        ("music" to "concept") to "counterexample_first",
    )

    private val defaultByType = mapOf(
        "concept" to "counterexample_first",
        "discrimination" to "counterexample_first",
        "visual" to "visual_model_first",
        "theorem" to "first_principles",
        "calculation" to "worked_example",
        "synthesis" to "scaffolded",
        "recurring_error" to "free_output_first",
        "consolidation" to "free_output_first",
        "expression" to "free_output_first",
    )

    private val courseDefault = mapOf(
        "oep" to "worked_example",
        "physics" to "visual_model_first",
        "chemistry" to "visual_model_first",
        "biology" to "counterexample_first",
        "chinese" to "free_output_first",
        "literature" to "free_output_first",
        "english" to "free_output_first",
        "gk_english" to "free_output_first",
        "gaokao_english" to "free_output_first",
        "music" to "visual_model_first",
    )

    private val metricWeights = mapOf(
        "independent_mastery" to 0.35,
        "transfer" to 0.25,
        "efficiency" to 0.20,
        "hint_improvement" to 0.10,
        "retention" to 0.10,
    )

    private val explorationRates = mapOf(
        "L0" to (0.60 to 0.40),
        "L1" to (0.60 to 0.40),
        "L2" to (0.75 to 0.25),
        "L3" to (0.90 to 0.10),
        "L4" to (0.90 to 0.10),
        "manual" to (1.00 to 0.00),
    )

    private fun normCourse(id: String): String {
        val cid = id.trim().lowercase()
        return if (cid == "gk_english") "gaokao_english" else cid
    }

    private fun courseMatches(specCourses: Set<String>, courseId: String): Boolean {
        if (specCourses.isEmpty()) return true
        val cid = normCourse(courseId)
        return cid in specCourses || (cid == "gaokao_english" && "gk_english" in specCourses)
    }

    fun inferKnowledgeType(
        courseId: String,
        text: String = "",
        stage: String = "lesson",
        priorState: String = "",
        repeatedError: Boolean = false,
    ): String {
        if (repeatedError || priorState == "weak") return "recurring_error"
        if (priorState in setOf("stable", "transfer")) return "consolidation"
        val cid = normCourse(courseId)
        val low = text.lowercase()
        return when {
            listOf("辨析", "区别", "易混", "对比", "异同", "区分").any { it in low } -> "discrimination"
            listOf("几何", "图像", "受力", "空间", "图形", "结构", "听觉", "音程", "和声", "节奏").any { it in low } -> "visual"
            listOf("定理", "公式", "推导", "守恒", "规律", "原理", "证明").any { it in low } -> "theorem"
            listOf("计算", "化简", "求解", "方程", "不等式", "求导", "积分", "配平").any { it in low } -> "calculation"
            listOf("写作", "表达", "作文", "鉴赏", "翻译", "口语", "读后感", "评论").any { it in low } -> "expression"
            listOf("综合", "压轴", "建模", "应用", "实际", "实验").any { it in low } -> "synthesis"
            stage == "diagnosis" -> "recurring_error"
            cid in setOf("english", "gaokao_english", "literature", "chinese") -> "expression"
            else -> "concept"
        }
    }

    fun defaultStrategy(courseId: String, knowledgeType: String = "concept"): String {
        val cid = normCourse(courseId)
        val kt = knowledgeType.trim().ifEmpty { "concept" }
        if (cid == "gaokao_english") defaultByCourseType["gk_english" to kt]?.let { return it }
        defaultByCourseType[cid to kt]?.let { return it }
        defaultByType[kt]?.let { return it }
        return courseDefault[cid] ?: "scaffolded"
    }

    fun candidateStrategies(courseId: String, knowledgeType: String = "concept", stage: String = "lesson"): List<String> {
        val cid = normCourse(courseId)
        val kt = knowledgeType.trim().ifEmpty { "concept" }
        val st = stage.trim().ifEmpty { "lesson" }
        val primary = defaultStrategy(cid, kt)
        val out = mutableListOf<String>()
        specs[primary]?.let { if (courseMatches(it.courses, cid) && st in it.stages) out.add(primary) }
        for ((sid, spec) in specs) {
            if (sid in out || !courseMatches(spec.courses, cid) || st !in spec.stages) continue
            if (kt in spec.knowledgeTypes) out.add(sid)
        }
        if (out.isEmpty()) {
            for ((sid, spec) in specs) {
                if (courseMatches(spec.courses, cid) && st in spec.stages) out.add(sid)
            }
        }
        return out.ifEmpty { listOf("scaffolded") }
    }

    fun formatStrategyInstruction(strategyId: String): String {
        val spec = specs[strategyId.trim()] ?: return ""
        return "【本轮教学方式】${spec.instruction}（自然融入讲解即可，不要提及策略编号、评分、切换或后台判断。）"
    }

    private data class EnrichedSample(
        val courseId: String,
        val chapterId: String,
        val abilityId: String,
        val questionId: String,
        val strategyId: String,
        val submittedAt: Long,
        val score: Double,
        val isTransfer: Boolean,
        val isRetention: Boolean,
        val durationMs: Double?,
        val episodeHints: Int?,
        val knowledgeType: String,
        val stage: String,
        val masteryBand: String,
        val diffBand: String,
        val novBand: String,
        val taskType: String,
    )

    private fun masteryBand(raw: String): String = when (raw.trim().lowercase()) {
        "stable", "transfer", "consolidation", "high" -> "high"
        "initial", "pending", "learning", "mid" -> "mid"
        "unseen", "weak", "conflict", "low" -> "low"
        else -> if (raw.isNotBlank()) "mid" else "unknown"
    }

    private fun diffBand(v: Double): String = when {
        v < 40.0 -> "easy"
        v >= 70.0 -> "hard"
        else -> "mid"
    }

    private fun novBand(v: Double): String = when {
        v < 35.0 -> "low"
        v >= 65.0 -> "high"
        else -> "mid"
    }

    private fun round1(v: Double): Double = (v * 10.0).roundToLong() / 10.0
    private fun round2(v: Double): Double = (v * 100.0).roundToLong() / 100.0
    private fun round4(v: Double): Double = (v * 10000.0).roundToLong() / 10000.0

    private fun seScore(p: Double, n: Int): Double {
        if (n <= 0) return 1.0
        val clamped = p.coerceIn(0.05, 0.95)
        return sqrt(clamped * (1.0 - clamped) / n)
    }

    private fun median(vals: List<Double>): Double? {
        if (vals.isEmpty()) return null
        val s = vals.sorted()
        val mid = s.size / 2
        return if (s.size % 2 == 0) (s[mid - 1] + s[mid]) / 2.0 else s[mid]
    }

    private fun isIndependent(ev: JSONObject): Boolean =
        !ev.optBoolean("assisted", false) && !ev.optBoolean("converted_to_practice", false) &&
            ev.optString("effective_mode") != "practice"

    private fun enrichSamples(evRows: List<JSONObject>, sessions: JSONObject, courseId: String): List<EnrichedSample> {
        val cidFilter = if (courseId.isBlank() || courseId == "all") "all" else normCourse(courseId)
        val sorted = TeachingOutcome.strategySamples(evRows, sessions)
            .filter { !it.optBoolean("voided", false) && isIndependent(it) }
            .sortedWith(compareBy({ it.optLong("submitted_at", 0L) }, { it.optString("id") }))
        val firstCtx = mutableMapOf<Triple<String, String, String>, String>()
        val firstDay = mutableMapOf<Triple<String, String, String>, String>()
        val out = mutableListOf<EnrichedSample>()
        for (r in sorted) {
            val rcid = normCourse(r.optString("course_id"))
            if (cidFilter != "all" && rcid != cidFilter) continue
            val strat = LearningAnalytics.normalizeStrategyId(r.optString("teaching_strategy"))
            if (strat.isEmpty()) continue
            val ses = sessions.optJSONObject(r.optString("session_id"))
            val epId = r.optString("episode_id")
            val ep = if (epId.isNotEmpty()) ses?.optJSONObject("teaching_episodes")?.optJSONObject(epId) else null
            val ch = r.optString("chapter_id")
            val ab = r.optString("ability_id")
            val qid = r.optString("question_id")
            val key = Triple(rcid, ch, ab)
            var ctx = r.optString("context_tag").trim()
            if (ctx.isNotEmpty() && (qid in ctx || ctx == ch)) ctx = ""
            var isTransfer = false
            if (ctx.isNotEmpty()) {
                val prev = firstCtx[key]
                if (prev == null) firstCtx[key] = ctx else if (prev != ctx) isTransfer = true
            }
            val day = r.optString("submitted_day")
            var isRetention = false
            if (day.isNotEmpty()) {
                val prev = firstDay[key]
                if (prev == null) firstDay[key] = day else if (day > prev) isRetention = true
            }
            val score = if (r.has("strategy_score")) r.optDouble("strategy_score", 0.0)
            else if (r.optBoolean("passed")) 1.0 else 0.0
            val dur = (ep?.optDouble("duration_ms", 0.0)?.takeIf { it > 0.0 })
                ?: r.optDouble("answer_ms", 0.0).takeIf { it > 0.0 }
                ?: r.optDouble("elapsed_ms", 0.0).takeIf { it > 0.0 }
            val hints = ep?.let { if (it.has("hint_count") && !it.isNull("hint_count")) it.optInt("hint_count") else null }
            val priorRaw = ep?.optString("prior_mastery").orEmpty()
            val kt = ep?.optString("knowledge_type")?.takeIf { it.isNotBlank() } ?: inferKnowledgeType(rcid, ch, priorState = priorRaw)
            out.add(
                EnrichedSample(
                    courseId = rcid, chapterId = ch, abilityId = ab, questionId = qid, strategyId = strat,
                    submittedAt = r.optLong("submitted_at", 0L), score = score.coerceIn(0.0, 1.0),
                    isTransfer = isTransfer, isRetention = isRetention, durationMs = dur, episodeHints = hints,
                    knowledgeType = kt, stage = ep?.optString("stage")?.ifBlank { "lesson" } ?: "lesson",
                    masteryBand = masteryBand(priorRaw),
                    diffBand = diffBand(r.optDouble("difficulty", 50.0)),
                    novBand = novBand(r.optDouble("novelty", 40.0)),
                    taskType = r.optString("question_type").ifBlank { "normal" },
                ),
            )
        }
        return out
    }

    private fun selectComparableBucket(
        samples: List<EnrichedSample>,
        courseId: String,
        knowledgeType: String,
        stage: String,
        mastery: String,
        diff: String,
        nov: String,
        taskType: String,
    ): Pair<String, List<EnrichedSample>> {
        val cid = normCourse(courseId)
        val base = samples.filter { cid == "all" || it.courseId == cid }
        if (base.isEmpty()) return "default" to emptyList()
        fun hasPair(rows: List<EnrichedSample>): Boolean =
            rows.groupingBy { it.strategyId }.eachCount().count { it.value >= MIN_SAMPLES_L1 } >= 2
        if (mastery.isNotBlank() && diff.isNotBlank() && nov.isNotBlank() && taskType.isNotBlank() &&
            knowledgeType.isNotBlank() && stage.isNotBlank()
        ) {
            val strict = base.filter {
                it.knowledgeType == knowledgeType && it.stage == stage && it.masteryBand == mastery &&
                    it.diffBand == diff && it.novBand == nov && it.taskType == taskType
            }
            if (hasPair(strict)) return "comparable_exact" to strict
        }
        if (knowledgeType.isNotBlank() && stage.isNotBlank()) {
            val lv1 = base.filter { it.knowledgeType == knowledgeType && it.stage == stage }
            if (hasPair(lv1)) return "course_type_stage" to lv1
        }
        if (knowledgeType.isNotBlank()) {
            val lv2 = base.filter { it.knowledgeType == knowledgeType }
            if (hasPair(lv2)) return "course_type" to lv2
        }
        return "course" to base
    }

    private data class StrategyRow(
        val id: String,
        val label: String,
        val samples: Int,
        val passRate: Double?,
        val composite: Double?,
        val availWeight: Double,
        val confidence: String,
        val failStreak: Int,
        val se: Double,
        val json: JSONObject,
    )

    private fun scoreBucket(samples: List<EnrichedSample>): List<StrategyRow> {
        val byStrat = samples.groupBy { it.strategyId }
        val medians = byStrat.mapValues { (_, rows) -> median(rows.mapNotNull { it.durationMs }) }
        val bestMed = medians.values.filterNotNull().filter { it > 0.0 }.minOrNull()
        return byStrat.entries.sortedBy { it.key }.map { (sid, rawRows) ->
            val rows = rawRows.sortedWith(compareBy({ it.submittedAt }, { it.questionId }))
            val n = rows.size
            val mastery = if (n > 0) rows.map { it.score }.average() else null
            val transfer = rows.filter { it.isTransfer }.takeIf { it.isNotEmpty() }?.map { it.score }?.average()
            val med = medians[sid]
            val efficiency = if (bestMed != null && med != null && med > 0.0) min(1.0, bestMed / med) else null
            val hVals = rows.mapNotNull { it.episodeHints?.coerceAtLeast(0) }
            val hintImp = if (hVals.isNotEmpty()) max(0.0, 1.0 - hVals.average() / 3.0) else null
            val retention = rows.filter { it.isRetention }.takeIf { it.isNotEmpty() }?.map { it.score }?.average()
            val dims = mapOf(
                "independent_mastery" to mastery, "transfer" to transfer,
                "efficiency" to efficiency, "hint_improvement" to hintImp, "retention" to retention,
            )
            val availW = metricWeights.entries.sumOf { (k, w) -> if (dims[k] != null) w else 0.0 }
            val composite = if (n >= MIN_SAMPLES_L1 && availW > 0.0) {
                round1(metricWeights.entries.sumOf { (k, w) -> (dims[k] ?: 0.0) * (if (dims[k] != null) w else 0.0) } / availW * 100.0)
            } else null
            var failStreak = 0
            for (x in rows.asReversed()) { if (x.score < 0.5) failStreak++ else break }
            val spec = specs[sid]
            val label = spec?.label ?: sid
            val conf = when {
                n >= MIN_SAMPLES_L3 && availW >= 0.7 -> "high"
                n >= MIN_SAMPLES_L1 -> "medium"
                else -> "low"
            }
            val se = if (n > 0) seScore(mastery ?: 0.0, n) else 1.0
            val json = JSONObject()
                .put("strategy_id", sid)
                .put("code", spec?.code.orEmpty())
                .put("label", label)
                .put("samples", n)
                .put("independent_pass_rate", mastery?.let { round4(it) } ?: JSONObject.NULL)
                .put("composite_score", composite ?: JSONObject.NULL)
                .put("score_display", composite?.toString() ?: "样本不足")
                .put("available_weight", round2(availW))
                .put("confidence", conf)
                .put("recent_fail_streak", failStreak)
                .put("se", round4(se))
            StrategyRow(sid, label, n, mastery?.let { round4(it) }, composite, round2(availW), conf, failStreak, se, json)
        }.sortedWith(
            compareBy<StrategyRow> { if (it.samples >= MIN_SAMPLES_L1) 0 else 1 }
                .thenByDescending { it.composite ?: -1.0 }
                .thenByDescending { it.passRate ?: -1.0 }
                .thenByDescending { it.samples }
                .thenBy { it.id },
        )
    }

    private data class TransitionState(
        val active: String,
        val obsSinceSwitch: Int,
        val stableBatches: Int,
        val lastAdjustment: JSONObject?,
    )

    private fun computeTransitions(samples: List<EnrichedSample>, fallback: String): TransitionState {
        val byStrat = mutableMapOf<String, MutableList<Double>>()
        var current = fallback
        var prev = ""
        var obs = 0
        var declining = 0
        var stableBatches = 0
        var lastAdj: JSONObject? = null
        for (s in samples.sortedWith(compareBy({ it.submittedAt }, { it.questionId }))) {
            byStrat.getOrPut(s.strategyId) { mutableListOf() }.add(s.score)
            if (s.strategyId == current) obs++
            if (prev.isNotEmpty() && s.strategyId == current && obs >= ROLLBACK_MIN_OBS) {
                val curRecent = byStrat[current].orEmpty().takeLast(obs)
                val prevScores = byStrat[prev].orEmpty()
                if (prevScores.isNotEmpty() && curRecent.isNotEmpty()) {
                    val curAvg = curRecent.average()
                    val prevAvg = prevScores.average()
                    if (curAvg < 0.34 && prevAvg - curAvg >= 0.25) {
                        val old = current
                        current = prev
                        prev = old
                        obs = 0
                        declining = 0
                        stableBatches = 0
                        lastAdj = JSONObject().put("from", old).put("to", current)
                            .put("reason", "新策略近期表现明显下滑，已回退至原策略")
                            .put("at", s.submittedAt).put("rollback", true)
                        continue
                    }
                }
            }
            if (prev.isNotEmpty() && obs < COOLDOWN_OBS) continue
            val qualified = byStrat.entries.filter { it.value.size >= MIN_SAMPLES_L3 }.map { (k, vals) ->
                val p = vals.average()
                Triple(k, p, vals.size)
            }.sortedWith(compareByDescending<Triple<String, Double, Int>> { it.second }.thenByDescending { it.third }.thenBy { it.first })
            if (qualified.size >= 2) {
                val (bestS, bestP, bestN) = qualified[0]
                val (_, secP, secN) = qualified[1]
                val margin = (bestP - secP) * 100.0
                val seGap = sqrt(seScore(bestP, bestN).let { it * it } + seScore(secP, secN).let { it * it }) * 100.0
                if (margin >= MIN_SCORE_MARGIN && margin >= seGap) {
                    if (bestS != current) {
                        val old = current
                        prev = old
                        current = bestS
                        obs = 0
                        declining = 0
                        stableBatches = 1
                        lastAdj = JSONObject().put("from", old).put("to", bestS)
                            .put("reason", "独立检验综合领先 ${round1(margin)} 分")
                            .put("at", s.submittedAt).put("rollback", false)
                    } else {
                        val curVals = byStrat[current].orEmpty()
                        if (curVals.size >= 18) {
                            val mid = curVals.size / 2
                            val early = curVals.subList(0, mid).average()
                            val late = curVals.subList(mid, curVals.size).average()
                            if (late < early - 0.10) {
                                declining++
                                if (declining >= 2 && prev.isNotEmpty()) {
                                    val old = current
                                    current = prev
                                    prev = old
                                    obs = 0
                                    declining = 0
                                    stableBatches = 0
                                    lastAdj = JSONObject().put("from", old).put("to", current)
                                        .put("reason", "连续两个窗口表现下滑，已重新评估并切换")
                                        .put("at", s.submittedAt).put("rollback", true)
                                }
                            } else {
                                declining = 0
                                stableBatches = min(4, stableBatches + 1)
                            }
                        }
                    }
                }
            }
        }
        return TransitionState(current, obs, stableBatches, lastAdj)
    }

    fun evaluatePolicyState(
        evRows: List<JSONObject>,
        sessions: JSONObject,
        courseId: String,
        knowledgeType: String = "",
        stage: String = "",
        masteryBand: String = "",
        diffBand: String = "",
        novBand: String = "",
        taskType: String = "",
    ): JSONObject {
        val cid = normCourse(courseId)
        val fallback = defaultStrategy(cid, knowledgeType.ifBlank { "concept" })
        val enriched = enrichSamples(evRows, sessions, cid)
        val (bucketLevel, bucketRows) = selectComparableBucket(
            enriched, cid, knowledgeType, stage, masteryBand, diffBand, novBand, taskType,
        )
        val rows = scoreBucket(bucketRows)
        val qL1 = rows.filter { it.samples >= MIN_SAMPLES_L1 }
        val qL3 = rows.filter { it.samples >= MIN_SAMPLES_L3 && it.composite != null }
        val tr = computeTransitions(bucketRows, fallback)

        var level = "L0"
        var preferred = fallback
        var actionable = false
        if (qL1.size == 1) {
            level = "L1"
            preferred = fallback
        } else if (qL1.size >= 2) {
            level = "L2"
            preferred = qL1[0].id
            if (qL3.size >= 2) {
                val top = qL3[0]
                val runner = qL3[1]
                val margin = (top.composite ?: 0.0) - (runner.composite ?: 0.0)
                val seGap = sqrt(top.se * top.se + runner.se * runner.se) * 100.0
                if (margin >= MIN_SCORE_MARGIN && margin >= seGap && tr.active == top.id) {
                    actionable = true
                    preferred = top.id
                    level = if (tr.stableBatches >= 2) "L4" else "L3"
                } else if (tr.lastAdjustment?.optBoolean("rollback") == true) {
                    preferred = tr.active
                }
            }
        }
        val (prefProb, expProb) = explorationRates[level] ?: (0.60 to 0.40)
        return JSONObject()
            .put("course_id", cid)
            .put("bucket_level", bucketLevel)
            .put("level", level)
            .put("actionable", actionable)
            .put("preferred_strategy", preferred)
            .put("default_strategy", fallback)
            .put("preferred_prob", prefProb)
            .put("explore_prob", expProb)
            .put("total_samples", bucketRows.size)
            .put("qualified_l1", qL1.size)
            .put("qualified_l3", qL3.size)
            .put("strategies", JSONArray(rows.map { it.json }))
            .put("last_adjustment", tr.lastAdjustment ?: JSONObject.NULL)
            .put("obs_since_switch", tr.obsSinceSwitch)
    }

    fun selectStrategy(
        evRows: List<JSONObject>,
        sessions: JSONObject,
        courseId: String,
        stage: String = "lesson",
        effectiveMode: String = "practice",
        text: String = "",
        priorState: String = "",
        repeatedError: Boolean = false,
        manualStrategy: String = "",
        episodeSlot: String = "",
        adaptiveEnabled: Boolean = true,
    ): JSONObject? {
        if (!adaptiveEnabled) return null
        if (effectiveMode in setOf("test", "review", "independent", "exam") || stage in setOf("exam", "independent_test")) {
            return null
        }
        val cid = normCourse(courseId)
        val kt = inferKnowledgeType(cid, text, stage, priorState, repeatedError)
        val candidates = candidateStrategies(cid, kt, stage)
        val manual = LearningAnalytics.normalizeStrategyId(manualStrategy)
        if (manual.isNotEmpty() && manual in specs) {
            return JSONObject()
                .put("strategy_id", manual)
                .put("strategy_version", STRATEGY_VERSION)
                .put("selection_reason", "manual")
                .put("knowledge_type", kt)
                .put("stage", stage)
                .put("policy_level", "manual")
                .put("instruction", formatStrategyInstruction(manual))
        }
        val policy = evaluatePolicyState(evRows, sessions, cid, knowledgeType = kt, stage = stage)
        var pref = policy.optString("preferred_strategy")
        if (pref !in candidates) pref = candidates.first()
        val alts = candidates.filter { it != pref }
        val streakMap = mutableMapOf<String, Int>()
        val sArr = policy.optJSONArray("strategies") ?: JSONArray()
        for (i in 0 until sArr.length()) {
            val o = sArr.optJSONObject(i) ?: continue
            streakMap[o.optString("strategy_id")] = o.optInt("recent_fail_streak", 0)
        }
        val pool = alts.filter { (streakMap[it] ?: 0) < 3 }.ifEmpty { alts }
        var reason = if (policy.optString("level") in setOf("L3", "L4")) "auto_recommended" else "default"
        var chosen = pref
        val expProb = policy.optDouble("explore_prob", 0.0)
        if (pool.isNotEmpty() && expProb > 0.0) {
            val raw = "$cid|$stage|$kt|$episodeSlot|${policy.optInt("total_samples")}"
            val digest = MessageDigest.getInstance("SHA-256").digest(raw.toByteArray(Charsets.UTF_8))
            val hi = ((digest[0].toLong() and 0xff) shl 24) or ((digest[1].toLong() and 0xff) shl 16) or
                ((digest[2].toLong() and 0xff) shl 8) or (digest[3].toLong() and 0xff)
            val roll = hi.toDouble() / 4294967296.0
            if (roll < expProb) {
                val lo = ((digest[4].toLong() and 0xff) shl 24) or ((digest[5].toLong() and 0xff) shl 16) or
                    ((digest[6].toLong() and 0xff) shl 8) or (digest[7].toLong() and 0xff)
                chosen = pool[(lo % pool.size.toLong()).toInt()]
                reason = "explore"
            }
        }
        return JSONObject()
            .put("strategy_id", chosen)
            .put("strategy_version", STRATEGY_VERSION)
            .put("selection_reason", reason)
            .put("knowledge_type", kt)
            .put("stage", stage)
            .put("policy_level", policy.optString("level"))
            .put("instruction", formatStrategyInstruction(chosen))
    }

    fun buildTeachingEffectReport(
        evRows: List<JSONObject>,
        sessions: JSONObject,
        courseId: String = "all",
        adaptiveEnabled: Boolean = true,
    ): JSONObject {
        val cid = if (courseId.isBlank() || courseId == "all") "all" else normCourse(courseId)
        val policy = evaluatePolicyState(evRows, sessions, cid)
        var episodeCount = 0
        sessions.keys().forEach { sid ->
            val s = sessions.optJSONObject(sid) ?: return@forEach
            if (cid != "all" && normCourse(s.optString("course_id")) != cid) return@forEach
            episodeCount += s.optJSONObject("teaching_episodes")?.length() ?: 0
        }
        val rows = policy.optJSONArray("strategies") ?: JSONArray()
        val seenIds = (0 until rows.length()).mapNotNull { rows.optJSONObject(it)?.optString("strategy_id") }.toSet()
        val unverified = JSONArray()
        for ((sid, spec) in specs) {
            if ((cid == "all" || courseMatches(spec.courses, cid)) && sid !in seenIds && unverified.length() < 8) {
                unverified.put(JSONObject().put("strategy_id", sid).put("label", spec.label))
            }
        }
        val prefId = policy.optString("preferred_strategy")
        val level = policy.optString("level")
        val enriched = enrichSamples(evRows, sessions, cid)
        val byType = JSONArray()
        for (kt in enriched.map { it.knowledgeType }.filter { it.isNotBlank() }.distinct().sorted()) {
            val kp = evaluatePolicyState(evRows, sessions, cid, knowledgeType = kt)
            val kl = kp.optString("level")
            if (kl in setOf("L2", "L3", "L4")) {
                val ps = kp.optString("preferred_strategy")
                byType.put(
                    JSONObject().put("knowledge_type", kt).put("level", kl)
                        .put("preferred_strategy", ps).put("preferred_label", specs[ps]?.label ?: ps),
                )
            }
        }
        val headline = if (level in setOf("L3", "L4") && prefId in specs) {
            "最近，你在通过「${specs.getValue(prefId).label}」学习后，独立解题的表现更好。"
        } else ""
        return JSONObject()
            .put("adaptive_enabled", adaptiveEnabled)
            .put("headline", headline)
            .put("level", level)
            .put("current_strategy", prefId)
            .put("current_label", specs[prefId]?.label ?: prefId)
            .put("actionable", policy.optBoolean("actionable"))
            .put("rows", rows)
            .put("last_adjustment", policy.opt("last_adjustment") ?: JSONObject.NULL)
            .put("unverified_candidates", unverified)
            .put("by_knowledge_type", byType)
            .put(
                "diagnostics",
                JSONObject()
                    .put("bucket_level", policy.optString("bucket_level"))
                    .put("policy_level", level)
                    .put("total_episodes", episodeCount)
                    .put("comparable_samples", policy.optInt("total_samples"))
                    .put("qualified_l1", policy.optInt("qualified_l1"))
                    .put("qualified_l3", policy.optInt("qualified_l3"))
                    .put("preferred_prob", policy.optDouble("preferred_prob"))
                    .put("explore_prob", policy.optDouble("explore_prob"))
                    .put("obs_since_switch", policy.optInt("obs_since_switch"))
                    .put("min_samples_l1", MIN_SAMPLES_L1)
                    .put("min_samples_l3", MIN_SAMPLES_L3),
            )
    }
}
