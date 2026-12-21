package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDateTime

/** 学科能力框架的定义、校验、版本差异对比、内置试点与单次模型生成。 */
object CompetencyFramework {
    val LEVELS = listOf("I", "II", "III", "IV", "V")

    fun levelRank(level: String?): Int = when (level?.trim()?.uppercase()) {
        "I" -> 1
        "II" -> 2
        "III" -> 3
        "IV" -> 4
        "V" -> 5
        else -> 0
    }

    fun rankToLevel(rank: Int): String = if (rank in 1..5) LEVELS[rank - 1] else ""

    private fun cloneObj(src: JSONObject): JSONObject = JSONObject(src.toString())

    private fun isPositiveFinite(v: Any?): Boolean {
        val d = when (v) {
            is Number -> v.toDouble()
            is String -> v.toDoubleOrNull() ?: return false
            else -> return false
        }
        return d.isFinite() && d > 0.0
    }

    private fun nowIso(): String = LocalDateTime.now().withNano(0).toString()

    private fun nonEmptyStrings(obj: JSONObject, key: String): List<String> =
        obj.optJSONArray(key)?.strings().orEmpty().map { it.trim() }.filter { it.isNotEmpty() }

    /** 校验能力框架结构合法性，返回 (是否合法, 错误列表)。 */
    fun validate(
        fw: JSONObject,
        validChapters: Set<String>? = null,
        forbiddenTitles: Set<String> = emptySet(),
        requireRichFields: Boolean = false,
    ): Pair<Boolean, List<String>> {
        val errors = mutableListOf<String>()
        val courseId = fw.optString("course_id").trim()
        if (courseId.isEmpty()) errors.add("course_id 不能为空")

        val dims = fw.optJSONArray("dimensions")
        if (dims == null || dims.length() == 0) {
            errors.add("dimensions 不能为空")
            return false to errors
        }

        val dimIds = mutableSetOf<String>()
        val abilityIds = mutableSetOf<String>()
        val normForbidden = forbiddenTitles.map { it.trim().lowercase() }.filter { it.isNotEmpty() }.toSet()
        var totalSubAbilities = 0
        var matchedForbiddenCount = 0

        for (i in 0 until dims.length()) {
            val dim = dims.optJSONObject(i)
            if (dim == null) {
                errors.add("dimensions[$i] 不是对象")
                continue
            }
            val did = dim.optString("id").trim()
            if (did.isEmpty()) errors.add("dimensions[$i].id 不能为空")
            else if (!dimIds.add(did)) errors.add("维度 ID 重复：$did")

            if (dim.optString("name").trim().isEmpty()) errors.add("维度 ${did.ifEmpty { "#$i" }} 缺少 name")
            if (dim.optString("description").trim().isEmpty()) errors.add("维度 ${did.ifEmpty { "#$i" }} 缺少 description")
            if (!dim.has("weight") || !isPositiveFinite(dim.opt("weight"))) {
                errors.add("维度 ${did.ifEmpty { "#$i" }} 的 weight 必须为正数")
            }

            val subs = dim.optJSONArray("sub_abilities")
            if (subs == null || subs.length() == 0) {
                errors.add("维度 ${did.ifEmpty { "#$i" }} 的 sub_abilities 不能为空")
                continue
            }

            for (j in 0 until subs.length()) {
                val ab = subs.optJSONObject(j)
                if (ab == null) {
                    errors.add("维度 $did 的 sub_abilities[$j] 不是对象")
                    continue
                }
                totalSubAbilities += 1
                val aid = ab.optString("id").trim()
                if (aid.isEmpty()) errors.add("维度 $did 的 sub_abilities[$j].id 不能为空")
                else if (!abilityIds.add(aid)) errors.add("子能力 ID 重复：$aid")

                val abName = ab.optString("name").trim()
                if (abName.isEmpty()) errors.add("子能力 ${aid.ifEmpty { "#$j" }} 缺少 name")
                else if (normForbidden.isNotEmpty() && abName.lowercase() in normForbidden) {
                    matchedForbiddenCount += 1
                }
                if (ab.optString("description").trim().isEmpty()) errors.add("子能力 ${aid.ifEmpty { "#$j" }} 缺少 description")

                val criteria = ab.optJSONObject("criteria")
                if (criteria == null) {
                    errors.add("子能力 ${aid.ifEmpty { "#$j" }} 缺少 criteria")
                } else {
                    for (lv in LEVELS) {
                        if (criteria.optString(lv).trim().isEmpty()) {
                            errors.add("子能力 ${aid.ifEmpty { "#$j" }} 缺少等级 $lv 的判定标准")
                        }
                    }
                }

                if (requireRichFields) {
                    if (nonEmptyStrings(ab, "observable_behaviors").isEmpty()) {
                        errors.add("子能力 ${aid.ifEmpty { "#$j" }} 缺少 observable_behaviors")
                    }
                    if (nonEmptyStrings(ab, "assessment_methods").isEmpty()) {
                        errors.add("子能力 ${aid.ifEmpty { "#$j" }} 缺少 assessment_methods")
                    }
                    if (nonEmptyStrings(ab, "typical_mistakes").isEmpty()) {
                        errors.add("子能力 ${aid.ifEmpty { "#$j" }} 缺少 typical_mistakes")
                    }
                }

                if (validChapters != null) {
                    val chArr = ab.optJSONArray("chapter_ids")
                    if (chArr != null) {
                        for (k in 0 until chArr.length()) {
                            val cid = chArr.optString(k).trim()
                            if (cid.isNotEmpty() && cid !in validChapters) {
                                errors.add("子能力 $aid 引用了无效章节：$cid")
                            }
                        }
                    }
                }
            }
        }

        if (normForbidden.isNotEmpty() && totalSubAbilities >= 3 && matchedForbiddenCount * 2 >= totalSubAbilities) {
            errors.add("子能力名称与课程大纲/课时标题高度重合（$matchedForbiddenCount/$totalSubAbilities），请重新按学科核心素养抽象。")
        }

        val chapterTargets = fw.optJSONObject("chapter_targets")
        if (chapterTargets != null) {
            val keys = chapterTargets.keys()
            while (keys.hasNext()) {
                val cid = keys.next()
                if (validChapters != null && cid !in validChapters) {
                    errors.add("chapter_targets 包含无效章节：$cid")
                }
                val tgt = chapterTargets.optJSONObject(cid)
                if (tgt == null) {
                    errors.add("chapter_targets.$cid 不是对象")
                    continue
                }
                val lv = tgt.optString("target_level").trim().uppercase()
                if (lv !in LEVELS) {
                    errors.add("chapter_targets.$cid 的 target_level 无效：$lv")
                }
                if (tgt.has("review_days") && tgt.optInt("review_days", 0) < 1) {
                    errors.add("chapter_targets.$cid 的 review_days 必须 >= 1")
                }
                val aids = tgt.optJSONArray("ability_ids")
                if (aids != null) {
                    for (k in 0 until aids.length()) {
                        val ref = aids.optString(k).trim()
                        if (ref.isNotEmpty() && ref !in abilityIds) {
                            errors.add("chapter_targets.$cid 引用了未知子能力：$ref")
                        }
                    }
                }
            }
        }

        return errors.isEmpty() to errors
    }

    private fun abilityContentKey(ab: JSONObject): String = listOf(
        ab.optString("name").trim(),
        ab.optString("description").trim(),
        ab.optJSONObject("criteria")?.let { c ->
            LEVELS.joinToString("|") { c.optString(it).trim() }
        }.orEmpty(),
        ab.optJSONArray("knowledge_points")?.strings().orEmpty().sorted().joinToString(","),
        ab.optJSONArray("chapter_ids")?.strings().orEmpty().sorted().joinToString(","),
        ab.optJSONArray("observable_behaviors")?.strings().orEmpty().sorted().joinToString(","),
        ab.optJSONArray("assessment_methods")?.strings().orEmpty().sorted().joinToString(","),
        ab.optJSONArray("typical_mistakes")?.strings().orEmpty().sorted().joinToString(","),
    ).joinToString("§")

    /** 对比新旧框架并递增版本；同名未变子能力保留原有 ID，同时追加 diff_log。 */
    fun diffAndBump(oldFw: JSONObject?, newFw: JSONObject): JSONObject {
        val next = cloneObj(newFw)
        if (!next.has("chapter_targets") || next.optJSONObject("chapter_targets") == null) {
            next.put("chapter_targets", JSONObject())
        }
        if (!next.has("knowledge_points") || next.optJSONObject("knowledge_points") == null) {
            next.put("knowledge_points", JSONObject())
        }
        if (next.optString("generated_at").isBlank()) {
            next.put("generated_at", nowIso())
        }

        if (oldFw == null) {
            if (next.optInt("version", 0) < 1) next.put("version", 1)
            if (next.optJSONArray("diff_log") == null) next.put("diff_log", JSONArray())
            return next
        }

        val oldVersion = oldFw.optInt("version", 1).coerceAtLeast(1)
        val oldAbilitiesById = linkedMapOf<String, JSONObject>()
        val oldIdsByName = mutableMapOf<String, MutableList<String>>()
        oldFw.optJSONArray("dimensions")?.objects().orEmpty().forEach { dim ->
            dim.optJSONArray("sub_abilities")?.objects().orEmpty().forEach { ab ->
                val aid = ab.optString("id").trim()
                if (aid.isEmpty()) return@forEach
                oldAbilitiesById[aid] = ab
                val nm = ab.optString("name").trim()
                if (nm.isNotEmpty()) oldIdsByName.getOrPut(nm) { mutableListOf() }.add(aid)
            }
        }

        val matchedOldIds = mutableSetOf<String>()
        val idRemap = mutableMapOf<String, String>()
        val newAbilities = mutableListOf<JSONObject>()
        next.optJSONArray("dimensions")?.objects().orEmpty().forEach { dim ->
            dim.optJSONArray("sub_abilities")?.objects().orEmpty().forEach { ab ->
                newAbilities.add(ab)
            }
        }

        // 先按 ID 精确匹配
        for (ab in newAbilities) {
            val aid = ab.optString("id").trim()
            if (aid in oldAbilitiesById) matchedOldIds.add(aid)
        }

        // 对未匹配的按唯一同名保留旧 ID
        val preserved = JSONArray()
        val added = JSONArray()
        val updated = JSONArray()
        for (ab in newAbilities) {
            val aid = ab.optString("id").trim()
            if (aid in oldAbilitiesById) {
                if (abilityContentKey(ab) != abilityContentKey(oldAbilitiesById.getValue(aid))) {
                    updated.put(aid)
                }
                continue
            }
            val nm = ab.optString("name").trim()
            val candidates = oldIdsByName[nm].orEmpty().filter { it !in matchedOldIds }
            if (candidates.size == 1) {
                val oldId = candidates.first()
                matchedOldIds.add(oldId)
                idRemap[aid] = oldId
                ab.put("id", oldId)
                preserved.put(oldId)
                if (abilityContentKey(ab) != abilityContentKey(oldAbilitiesById.getValue(oldId))) {
                    updated.put(oldId)
                }
            } else {
                added.put(aid)
            }
        }

        if (idRemap.isNotEmpty()) {
            val ct = next.optJSONObject("chapter_targets")
            ct?.keys()?.forEach { cid ->
                val arr = ct.optJSONObject(cid)?.optJSONArray("ability_ids") ?: return@forEach
                val remapped = JSONArray()
                for (i in 0 until arr.length()) {
                    val raw = arr.optString(i)
                    remapped.put(idRemap[raw] ?: raw)
                }
                ct.optJSONObject(cid)?.put("ability_ids", remapped)
            }
        }

        val removed = JSONArray()
        for (oldId in oldAbilitiesById.keys) {
            if (oldId !in matchedOldIds) removed.put(oldId)
        }

        val diffLog = JSONArray()
        oldFw.optJSONArray("diff_log")?.let { oldLog ->
            for (i in 0 until oldLog.length()) diffLog.put(oldLog.opt(i))
        }
        val toVersion = maxOf(oldVersion, next.optInt("version", 0)) + 1
        diffLog.put(
            JSONObject()
                .put("from_version", oldVersion)
                .put("to_version", toVersion)
                .put("at", nowIso())
                .put("added", added)
                .put("removed", removed)
                .put("updated", updated)
                .put("preserved_ids", preserved),
        )
        next.put("version", toVersion)
        next.put("diff_log", diffLog)
        return next
    }

    /** 查找子能力及其所属维度，返回 (dimension, subAbility)。 */
    fun findAbility(fw: JSONObject, abilityId: String): Pair<JSONObject?, JSONObject?> {
        if (abilityId.isBlank()) return null to null
        val dims = fw.optJSONArray("dimensions") ?: return null to null
        for (i in 0 until dims.length()) {
            val dim = dims.optJSONObject(i) ?: continue
            val subs = dim.optJSONArray("sub_abilities") ?: continue
            for (j in 0 until subs.length()) {
                val ab = subs.optJSONObject(j) ?: continue
                if (ab.optString("id") == abilityId) return dim to ab
            }
        }
        return null to null
    }

    /** 生成供评分或出题使用的候选子能力列表；strict=true 时仅返回显式关联到该章的能力。 */
    fun candidateAbilities(fw: JSONObject, chapterId: String, limit: Int = 12, strict: Boolean = false): JSONArray {
        val out = JSONArray()
        if (limit <= 0) return out
        val dims = fw.optJSONArray("dimensions") ?: return out
        val targetSet = fw.optJSONObject("chapter_targets")?.optJSONObject(chapterId)
            ?.optJSONArray("ability_ids")?.strings()?.toSet().orEmpty()

        val matched = mutableListOf<JSONObject>()
        val rest = mutableListOf<JSONObject>()

        for (i in 0 until dims.length()) {
            val dim = dims.optJSONObject(i) ?: continue
            val did = dim.optString("id")
            val dname = dim.optString("name")
            val subs = dim.optJSONArray("sub_abilities") ?: continue
            for (j in 0 until subs.length()) {
                val ab = subs.optJSONObject(j) ?: continue
                val aid = ab.optString("id")
                val chapters = ab.optJSONArray("chapter_ids")?.strings().orEmpty()
                val compact = JSONObject()
                    .put("id", aid)
                    .put("name", ab.optString("name"))
                    .put("dimension_id", did)
                    .put("dimension_name", dname)
                    .put("chapter_ids", JSONArray(chapters))
                if (chapterId.isNotBlank() && (chapterId in chapters || aid in targetSet)) {
                    matched.add(compact)
                } else {
                    rest.add(compact)
                }
            }
        }

        val chosen = if (strict && chapterId.isNotBlank()) matched else (matched + rest)
        for (item in chosen.take(limit)) {
            out.put(item)
        }
        return out
    }

    /** 构建试点或通用初始能力框架，不依赖外部资源。 */
    fun buildPilot(courseId: String): JSONObject = when (courseId) {
        "oep" -> buildMathPilot()
        "physics" -> buildPhysicsPilot()
        else -> buildGenericPilot(courseId)
    }

    private fun criteria(l1: String, l2: String, l3: String, l4: String, l5: String): JSONObject = JSONObject()
        .put("I", l1)
        .put("II", l2)
        .put("III", l3)
        .put("IV", l4)
        .put("V", l5)

    private fun subAbility(
        id: String,
        name: String,
        desc: String,
        criteria: JSONObject,
        kps: List<String>,
        chapters: List<String>,
        observableBehaviors: List<String> = listOf("能独立识别关键条件并给出清晰依据", "能在变式情境下复用该能力"),
        assessmentMethods: List<String> = listOf("无提示独立解题", "跨情境变式复验"),
        typicalMistakes: List<String> = listOf("遗漏隐含前提或边界条件", "推理步骤跳转导致结论失真"),
    ): JSONObject = JSONObject()
        .put("id", id)
        .put("name", name)
        .put("description", desc)
        .put("criteria", criteria)
        .put("knowledge_points", JSONArray(kps))
        .put("chapter_ids", JSONArray(chapters))
        .put("observable_behaviors", JSONArray(observableBehaviors))
        .put("assessment_methods", JSONArray(assessmentMethods))
        .put("typical_mistakes", JSONArray(typicalMistakes))

    private fun dimension(
        id: String,
        name: String,
        desc: String,
        weight: Double,
        subs: List<JSONObject>,
    ): JSONObject = JSONObject()
        .put("id", id)
        .put("name", name)
        .put("description", desc)
        .put("weight", weight)
        .put("sub_abilities", JSONArray(subs))

    private fun chapterTarget(
        level: String,
        abilityIds: List<String>,
        reviewDays: Int,
        summary: String,
    ): JSONObject = JSONObject()
        .put("target_level", level)
        .put("ability_ids", JSONArray(abilityIds))
        .put("review_days", reviewDays)
        .put("summary", summary)

    private fun buildMathPilot(): JSONObject = JSONObject()
        .put("course_id", "oep")
        .put("version", 1)
        .put("generated_at", nowIso())
        .put("model", "pilot")
        .put(
            "dimensions",
            JSONArray(
                listOf(
                    dimension(
                        "dim_logic",
                        "逻辑推理",
                        "识别前提约束、拆分讨论边界并完成严谨论证的能力。",
                        1.3,
                        listOf(
                            subAbility(
                                "ab_case_analysis",
                                "条件分析与分类讨论",
                                "围绕参数、定义域与符号变化建立不重不漏的讨论分支。",
                                criteria(
                                    "能在提示下识别需要讨论的参数或条件。",
                                    "能写出基本分类情形，偶有边界遗漏。",
                                    "能独立完成常见含参问题的完整分类并检验端点。",
                                    "能在陌生综合题中自主设计最优分类标准且无冗余。",
                                    "隔日变式复验仍能零遗漏完成多层分类并给出严谨结论。",
                                ),
                                listOf("含参讨论", "端点检验", "绝对值与分段函数"),
                                listOf("M01", "M02", "M03", "M04"),
                            ),
                            subAbility(
                                "ab_proof_chain",
                                "推理链与充要性论证",
                                "用规范逻辑语言组织充分性、必要性与反证推理。",
                                criteria(
                                    "能复述常见性质的判定步骤。",
                                    "能写出单向推导，易混淆充分与必要条件。",
                                    "能独立完成常规单调性、奇偶性与集合关系证明。",
                                    "能在综合论证中严谨衔接多步推理并排查循环论证。",
                                    "隔日新情境下能准确区分充要性并补全反例说明。",
                                ),
                                listOf("充分必要条件", "单调性证明", "反例构造"),
                                listOf("M01", "M02", "M05"),
                            ),
                        ),
                    ),
                    dimension(
                        "dim_model",
                        "函数与建模",
                        "将代数与实际情境转化为函数关系并借助图像分析的能力。",
                        1.2,
                        listOf(
                            subAbility(
                                "ab_func_modeling",
                                "函数性质与图像分析",
                                "综合运用定义域、单调性、奇偶性与值域刻画函数行为。",
                                criteria(
                                    "能在提示下读出函数基本图像特征。",
                                    "能独立判断基本初等函数的单调性与对称性。",
                                    "能联立多项性质快速分析复合函数变化趋势。",
                                    "能在含参新定义函数中构建图像草图并定位零点极值。",
                                    "跨天复验中能稳定迁移数形结合策略解决综合问题。",
                                ),
                                listOf("函数单调性", "奇偶性与对称性", "函数零点"),
                                listOf("M01", "M02"),
                            ),
                            subAbility(
                                "ab_transform",
                                "等价转化与换元消参",
                                "通过换元、构造辅助函数或消参将陌生问题归约为熟悉模型。",
                                criteria(
                                    "能识别提示给出的换元形式。",
                                    "能在常见结构下完成简单换元。",
                                    "能独立完成等价转化并同步追踪新变量范围。",
                                    "能在综合题中自主构造目标函数并简化结构。",
                                    "隔日变式下能准确完成复杂转化且变量范围无误。",
                                ),
                                listOf("换元法", "等价变形", "参数分离"),
                                listOf("M02", "M03", "M04"),
                            ),
                        ),
                    ),
                    dimension(
                        "dim_calc",
                        "运算与核验",
                        "保持代数变形精确度并在关键节点回验边界与结论的能力。",
                        1.0,
                        listOf(
                            subAbility(
                                "ab_symbolic_calc",
                                "代数变形与精确运算",
                                "准确执行因式分解、通分、不等式放缩与指对数运算。",
                                criteria(
                                    "能在引导下完成基础代数化简。",
                                    "能独立完成常规计算，偶尔出现符号失误。",
                                    "能稳定完成多步含参代数变形并保持步骤清晰。",
                                    "能选择简捷运算路径控制复杂表达式的误差。",
                                    "隔日综合题中持续保持高准确率与规范书写。",
                                ),
                                listOf("不等式变形", "指对数运算", "方程求解"),
                                listOf("M01", "M02", "M03"),
                            ),
                            subAbility(
                                "ab_boundary_check",
                                "定义域与边界回验",
                                "主动检查分母非零、偶次根式、真数正值及区间开闭。",
                                criteria(
                                    "在提醒下能补写明显定义域限制。",
                                    "能写出定义域，但求解末尾容易忘记取交集。",
                                    "能习惯性在首尾核验定义域和端点取等条件。",
                                    "能对隐藏约束（如判别式、增根）进行系统回验。",
                                    "跨天复验中零边界失误并能自查出预设陷阱。",
                                ),
                                listOf("定义域优先", "端点取等", "增根排查"),
                                listOf("M01", "M02", "M04"),
                            ),
                        ),
                    ),
                ),
            ),
        )
        .put(
            "chapter_targets",
            JSONObject()
                .put("M01", chapterTarget("III", listOf("ab_case_analysis", "ab_func_modeling", "ab_boundary_check"), 3, "函数概念与性质核心基石"))
                .put("M02", chapterTarget("IV", listOf("ab_case_analysis", "ab_proof_chain", "ab_func_modeling", "ab_transform"), 3, "函数综合、分类讨论与参数分析"))
                .put("M03", chapterTarget("III", listOf("ab_case_analysis", "ab_transform", "ab_symbolic_calc"), 5, "基本初等函数与代数转化"))
                .put("M04", chapterTarget("III", listOf("ab_case_analysis", "ab_transform", "ab_boundary_check"), 5, "方程不等式与综合边界检验")),
        )
        .put(
            "knowledge_points",
            JSONObject()
                .put("kp_domain", "函数定义域与隐含约束")
                .put("kp_monotonic", "单调性与参数分类讨论")
                .put("kp_parity", "奇偶性判定与对称转化")
                .put("kp_zero", "零点存在性与区间定位"),
        )
        .put("diff_log", JSONArray())

    private fun buildPhysicsPilot(): JSONObject = JSONObject()
        .put("course_id", "physics")
        .put("version", 1)
        .put("generated_at", nowIso())
        .put("model", "pilot")
        .put(
            "dimensions",
            JSONArray(
                listOf(
                    dimension(
                        "dim_phys_model",
                        "物理建模",
                        "将实际运动与受力场景抽象为清晰物理模型的能力。",
                        1.3,
                        listOf(
                            subAbility(
                                "ab_circular_force",
                                "圆周运动受力与向心力建模",
                                "准确识别圆周运动的圆心、半径与提供向心力的合力来源。",
                                criteria(
                                    "能在提示下指出圆周运动的圆心和向心力方向。",
                                    "能分析水平匀速圆周运动的基础受力。",
                                    "能独立列出圆周运动径向与切向方程并求解。",
                                    "能处理竖直面圆周运动及摩擦/弹力突变情境。",
                                    "隔日变式下能稳定拆解复杂组合圆周运动并判断临界点。",
                                ),
                                listOf("向心力来源", "圆周运动", "竖直面临界速度"),
                                listOf("P03", "P04"),
                            ),
                            subAbility(
                                "ab_system_isolation",
                                "研究对象与整体隔离",
                                "灵活切换整体法与隔离法分析多体连接系统。",
                                criteria(
                                    "能在引导下选出单个研究对象画受力图。",
                                    "能对简单两体系统分别受力分析。",
                                    "能根据内力/外力需求主动切换整体与隔离法。",
                                    "能处理存在相对运动趋势与临界滑动的多体问题。",
                                    "跨天复验中能迅速构建最简方程组解决综合连接体。",
                                ),
                                listOf("受力分析", "整体法与隔离法", "内力外力"),
                                listOf("P01", "P02", "P03"),
                            ),
                        ),
                    ),
                    dimension(
                        "dim_phys_law",
                        "规律与临界",
                        "在多过程问题中匹配恰当物理规律并定位临界状态的能力。",
                        1.2,
                        listOf(
                            subAbility(
                                "ab_law_apply",
                                "动力学与守恒规律综合",
                                "在牛顿定律、动能定理、机械能与动量守恒之间精准选型。",
                                criteria(
                                    "能记住常用定律的公式形式。",
                                    "能在单过程题中套用指定规律。",
                                    "能独立判断守恒条件并串联两段物理过程。",
                                    "能在含摩擦或变力的多过程题中选择最简规律组合。",
                                    "隔日新情境下能准确验证适用条件并完成完整求解。",
                                ),
                                listOf("牛顿第二定律", "动能定理", "机械能守恒"),
                                listOf("P02", "P03", "P04"),
                            ),
                            subAbility(
                                "ab_critical_state",
                                "临界条件与极值分析",
                                "捕捉脱离、恰好滑动、速度极值等状态突变判据。",
                                criteria(
                                    "能在提醒下识别常见临界关键词。",
                                    "能写出绳/杆圆周运动最高点的基本条件。",
                                    "能独立建立摩擦、弹力归零等临界不等式。",
                                    "能在圆周运动与平抛衔接中准确追踪多临界分支。",
                                    "跨天变式复验能零遗漏判定所有可能临界状态。",
                                ),
                                listOf("临界状态", "绳杆模型", "静摩擦上限"),
                                listOf("P03", "P04"),
                            ),
                        ),
                    ),
                    dimension(
                        "dim_phys_check",
                        "符号与核验",
                        "维护矢量方向规范并通过量纲与极限情况检查答案合理性。",
                        1.0,
                        listOf(
                            subAbility(
                                "ab_vector_sign",
                                "矢量方向与符号规范",
                                "建系明确正方向，避免力、速度与加速度符号混用。",
                                criteria(
                                    "能在引导下为直线运动规定正方向。",
                                    "能完成正交分解并写出分量形式。",
                                    "能在二维运动中保持矢量正负号前后一致。",
                                    "能根据运动变化动态调整坐标系简化分量计算。",
                                    "隔日综合题中全程零符号错误。",
                                ),
                                listOf("正交分解", "正方向规定", "加速度方向"),
                                listOf("P01", "P02", "P03"),
                            ),
                            subAbility(
                                "ab_result_sanity",
                                "量纲与极限值核验",
                                "用单位制和极端参数检验推导结果的物理合理性。",
                                criteria(
                                    "能辨识基础物理量的常用单位。",
                                    "能在提醒下核对最终结果的单位。",
                                    "能主动用特殊值或量纲验证公式表达式。",
                                    "能通过极限趋势反向定位推导中的系数或符号错漏。",
                                    "跨天复验养成先验后答习惯且自检命中率高。",
                                ),
                                listOf("量纲检验", "极限分析", "物理合理性"),
                                listOf("P01", "P03", "P04"),
                            ),
                        ),
                    ),
                ),
            ),
        )
        .put(
            "chapter_targets",
            JSONObject()
                .put("P01", chapterTarget("III", listOf("ab_system_isolation", "ab_vector_sign", "ab_result_sanity"), 5, "直线运动与矢量基础"))
                .put("P02", chapterTarget("III", listOf("ab_system_isolation", "ab_law_apply", "ab_vector_sign"), 3, "牛顿定律与受力分析"))
                .put("P03", chapterTarget("IV", listOf("ab_circular_force", "ab_critical_state", "ab_law_apply"), 3, "圆周运动与向心力临界分析"))
                .put("P04", chapterTarget("IV", listOf("ab_circular_force", "ab_critical_state", "ab_law_apply", "ab_result_sanity"), 3, "功、能量与圆周综合")),
        )
        .put(
            "knowledge_points",
            JSONObject()
                .put("kp_circular", "圆周运动向心力与临界条件")
                .put("kp_free_body", "整体隔离与受力平衡")
                .put("kp_energy", "动能定理与守恒条件"),
        )
        .put("diff_log", JSONArray())

    private fun buildGenericPilot(courseId: String): JSONObject = JSONObject()
        .put("course_id", courseId.ifBlank { "general" })
        .put("version", 1)
        .put("generated_at", nowIso())
        .put("model", "pilot")
        .put(
            "dimensions",
            JSONArray(
                listOf(
                    dimension(
                        "dim_comprehension",
                        "概念理解",
                        "准确理解核心概念、定义边界与基本规则。",
                        1.0,
                        listOf(
                            subAbility(
                                "ab_concept_clarity",
                                "核心概念辨析",
                                "区分易混概念并说明适用前提。",
                                criteria(
                                    "能在提示下辨认基础概念。",
                                    "能复述主要定义，易混淆相邻概念。",
                                    "能独立辨析概念边界并举例说明。",
                                    "能在新材料中准确调用概念解释现象。",
                                    "隔日复验仍能稳定完成易混概念辨析。",
                                ),
                                listOf(),
                                listOf(),
                            ),
                            subAbility(
                                "ab_rule_scope",
                                "规则前提识别",
                                "在应用结论前主动核查成立条件。",
                                criteria(
                                    "在提醒下注意到规则限制条件。",
                                    "能记住常见前提条件。",
                                    "能独立在解题前核对适用范围。",
                                    "能识别隐蔽前提并修正错误套用。",
                                    "隔日综合情境下无误判条件问题。",
                                ),
                                listOf(),
                                listOf(),
                            ),
                        ),
                    ),
                    dimension(
                        "dim_application",
                        "方法应用",
                        "结合问题特征选择策略并完成规范拆解与输出。",
                        1.2,
                        listOf(
                            subAbility(
                                "ab_method_select",
                                "策略选择与拆解",
                                "将复杂任务拆解为可执行步骤并匹配方法。",
                                criteria(
                                    "能在引导下完成单步操作。",
                                    "能按固定模板处理标准题型。",
                                    "能独立选择合适的解题步骤。",
                                    "能在变式题中灵活调整路径。",
                                    "隔日跨情境能自主规划完整解法。",
                                ),
                                listOf(),
                                listOf(),
                            ),
                            subAbility(
                                "ab_execution_accuracy",
                                "执行准确与完整性",
                                "保持过程严谨、要点完整、表达清晰。",
                                criteria(
                                    "能写出部分关键步骤。",
                                    "能完成主体步骤但细节偶有缺失。",
                                    "能独立产出完整且正确的解答。",
                                    "在综合任务中保持高准确度与条理性。",
                                    "隔日复验稳定输出高质量完整解答。",
                                ),
                                listOf(),
                                listOf(),
                            ),
                        ),
                    ),
                    dimension(
                        "dim_reflection",
                        "复盘迁移",
                        "自查失误原因并在新情境下稳定迁移。",
                        1.0,
                        listOf(
                            subAbility(
                                "ab_error_check",
                                "自我检验与纠错",
                                "主动发现推理或结果中的漏洞并修正。",
                                criteria(
                                    "在指出错误后能理解原因。",
                                    "能在提示下定位关键失误点。",
                                    "能独立复查常见易错点。",
                                    "能准确归因并提出防错策略。",
                                    "隔日同类型任务不再重复同类失误。",
                                ),
                                listOf(),
                                listOf(),
                            ),
                            subAbility(
                                "ab_transfer",
                                "变式迁移与保持",
                                "在陌生条件与跨天延迟后保持稳定表现。",
                                criteria(
                                    "熟悉原题形式下能正确作答。",
                                    "轻微改动条件后需要少量提示。",
                                    "能独立应对常规变式。",
                                    "能在高新颖度情境下完成知识迁移。",
                                    "跨天变式复验依然独立稳定通过。",
                                ),
                                listOf(),
                                listOf(),
                            ),
                        ),
                    ),
                ),
            ),
        )
        .put("chapter_targets", JSONObject())
        .put("knowledge_points", JSONObject())
        .put("diff_log", JSONArray())

    private fun extractJsonObject(raw: String): JSONObject {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) throw IllegalArgumentException("模型返回为空")
        val unfenced = if (trimmed.startsWith("```")) {
            val firstNl = trimmed.indexOf('\n')
            val body = if (firstNl >= 0) trimmed.substring(firstNl + 1) else trimmed.removePrefix("```")
            val endFence = body.lastIndexOf("```")
            if (endFence >= 0) body.substring(0, endFence).trim() else body.trim()
        } else {
            trimmed
        }
        val start = unfenced.indexOf('{')
        val end = unfenced.lastIndexOf('}')
        if (start < 0 || end <= start) throw IllegalArgumentException("模型返回中未找到 JSON 对象")
        return JSONObject(unfenced.substring(start, end + 1))
    }

    /** 单次请求模型生成或修订独立学科能力框架；失败时保留旧框架并原样返回错误原因。 */
    fun generateWithModel(
        courseId: String,
        outlineText: String,
        oldFw: JSONObject?,
        chat: (String, String) -> String,
        forbiddenTitles: Set<String> = emptySet(),
    ): Pair<JSONObject?, String> {
        val system = """
            你是学科核心素养与评价体系架构师。请独立于具体课时标题与章节目录，基于该学科的本质认知与迁移要求设计长期素养框架。
            请仅输出一个合法 JSON 对象，不要附加解释或 markdown 标记。
            硬性要求：
            1. 顶层必须包含：course_id, version, dimensions (含 id, name, description, weight>0, sub_abilities),
               chapter_targets (每章含 target_level I..V, ability_ids, review_days>=1, summary), knowledge_points。
            2. 每个 sub_ability 必须包含：
               - id, name, description
               - criteria (含 I/II/III/IV/V 五档非空判定标准)
               - observable_behaviors (非空字符串数组：学生展现该能力的可观测行为)
               - assessment_methods (非空字符串数组：如何通过独立作答/变式/综合题测评该能力)
               - typical_mistakes (非空字符串数组：典型失误表现)
               - knowledge_points (字符串数组)
               - chapter_ids (可跨章节关联的 chapter_id 数组)
            3. 严禁照搬微课标题或章节名作为子能力名称；素养是对跨章节可迁移能力的抽象。
            4. 若提供了旧框架，同名且未实质变化的子能力请沿用原 id。
        """.trimIndent()
        val user = JSONObject()
            .put("course_id", courseId)
            .put("outline", outlineText.take(12000))
            .apply {
                if (forbiddenTitles.isNotEmpty()) {
                    put("forbidden_sub_ability_names", JSONArray(forbiddenTitles.take(120)))
                }
                if (oldFw != null) put("existing_framework", oldFw)
            }
            .toString()
        val raw = try {
            chat(system, user)
        } catch (e: Exception) {
            return oldFw to "生成能力框架失败：${e.message ?: e.javaClass.simpleName}"
        }
        val parsed = try {
            extractJsonObject(raw)
        } catch (e: Exception) {
            return oldFw to "解析能力框架失败：${e.message ?: e.javaClass.simpleName}"
        }
        if (parsed.optString("course_id").isBlank()) parsed.put("course_id", courseId)
        val (ok, errors) = validate(parsed, forbiddenTitles = forbiddenTitles, requireRichFields = true)
        if (!ok) {
            return oldFw to "能力框架校验未通过：${errors.joinToString("；")}"
        }
        return diffAndBump(oldFw, parsed) to ""
    }
}
