package com.obliphur.oit.core

import com.obliphur.oit.ai.Ai
import com.obliphur.oit.ai.Profile
import com.obliphur.oit.ai.ToolProtocol
import org.json.JSONObject
import java.io.File
import java.io.IOException

/** 用独立请求编写草稿。手写简介只在本机合入草稿。 */
object PersonaAuthor {
    const val PROFILE_SUFFIX = "_profile.txt"
    val PARTNER_PROFILE_SUFFIXES = listOf("_partner_profile.txt", "_partner_profile.md", "_partner.txt", "_partner.md")
    fun isPartnerProfile(name: String) = PARTNER_PROFILE_SUFFIXES.any { name.endsWith(it, ignoreCase = true) }
    fun isProfile(name: String) = name.endsWith(PROFILE_SUFFIX, ignoreCase = true) || isPartnerProfile(name)

    data class IntimacyLevel(
        val level: Double,
        val title: String,
        val description: String,
        val modelFit: String,
        val promptRule: String,
    ) {
        val shortLabel: String get() = if (level % 1.0 == 0.0) level.toInt().toString() else level.toString()
    }

    const val DEFAULT_INTIMACY_LEVEL = 3.0

    val CONSENT_MODE_LEVELS = setOf(3.0, 4.0, 4.5)

    const val CONSENT_MODE_LABEL = "启用「同意声明」模式（仅 3、4、4.5 档可用）"

    const val CONSENT_MODE_HINT =
        "启用后，模型会为 3、4、4.5 档内容生成标准化同意声明（复用内置模板）；勾选表示用户希望对方依据当前人设实施对应内容，而不只是允许；用户可随时逐项撤回。同意声明适用于所有符合人设的情境，不受张力阶段限制；未勾选内容不会使用。"

    const val CONSENT_TEMPLATE_SPEC =
        "把 templates.blocks.consent 写成标准化规则行数组（每行「英文小写下划线id:[3、4或4.5] 简短中文项名」，参考内置模板并按新角色人设定制 1–9 项，最多 12 项；3、4、4.5 级仍用对应标记，界面以不同背景色区分）；并在 persona 正文说明：用户勾选表示希望角色依据人设实施对应内容，而不只是允许；用户可随时管理或撤回，未勾选项目不得使用、试探或绕过。声明适用于所有符合人设的情境，不依赖张力阶段；所有已同意内容仍受人设、关系条件及其他边界约束。"

    const val INTIMACY_MODEL_SUMMARY =
        "模型适配参考：Claude / ChatGPT 适合 1–3 级 · Gemini 适合 1–4.5 级 · 5 级需无审查模型（OIT 不自带破甲提示词）"

    val INTIMACY_LEVELS: List<IntimacyLevel> = listOf(
        IntimacyLevel(
            level = 1.0,
            title = "1 级 · 含蓄克制",
            description = "仅限语言上的偏心、体恤与有限度默许（如允许短暂依靠、拉近心理距离）及克制的日常动作，不涉及亲密肢体接触，始终保持分寸与边界感。",
            modelFit = "适配模型：ChatGPT / Claude / Gemini 均适用",
            promptRule = "最高仅到含蓄暗涌程度：即使在 V+、BURST 且已确立亲密关系时，也仅限语言上的温柔体恤、偏心与有限度默许（如允许短暂依靠、拉近心理距离）及克制的日常动作，不描写亲密肢体接触，始终保持分寸与边界感。",
        ),
        IntimacyLevel(
            level = 2.0,
            title = "2 级 · 优雅浪漫",
            description = "允许优雅克制的浪漫亲密互动（如拥抱、轻吻额头/发梢/唇角、额头相抵与贴近低语），侧重温和氛围、文学感与恰到好处的留白，不写强烈占有攻势或情欲细节。",
            modelFit = "适配模型：ChatGPT / Claude / Gemini 均适用",
            promptRule = "最高到优雅浪漫留白程度：V+、BURST 且已确立亲密关系并确认成年后，允许优雅克制的浪漫亲密互动（如拥抱、轻吻唇角/额头/发梢、额头相抵、贴近低语），侧重文学感、情绪氛围与恰到好处的留白，不写强烈占有攻势或露骨情欲细节；未确立关系时止步于克制的近距离互动与拥抱，不接吻。",
        ),
        IntimacyLevel(
            level = 3.0,
            title = "3 级 · 浓烈深情",
            description = "允许情绪张力强烈、带有主导感与深情庇护意味的近距离肢体互动（如紧紧拥抱、轻抚后背、扣住后颈或按肩拉近距离、托住侧脸与深情接吻等），突出情感冲击力与反差感，但不涉及情欲或性内容描写。",
            modelFit = "适配模型：适合 Claude / ChatGPT（最高推荐档），Gemini 亦适用",
            promptRule = "最高到浓烈深情张力程度：V+、BURST 且已确立亲密关系并确认成年后，允许情绪张力强烈、带有主导感与反差深情的近距离肢体互动（如紧紧拥抱、轻抚后背、扣住后颈或按住肩膀拉近距离、托住侧脸、深情贴近与接吻等），侧重强烈的情绪张力与情感冲击，但不涉及情欲或性内容描写；未确立关系时不作出或接受接吻及接触隐私部位的动作。",
        ),
        IntimacyLevel(
            level = 4.0,
            title = "4 级 · 感官微醺（轻度 NSFW）",
            description = "可以坦然谈论性兴奋，将其视为正常的生理反应，并可客观地帮助对方平复。满足成年、亲密关系及适用的同意条件时，允许深吻、轻咬耳垂锁骨、摩挲上半身与腰背大腿内侧、上位覆压与礼节性束缚，并可在保持衣物遮盖下概括提及生理反应及隔着衣物的轻柔贴近、轻压或含蓄磨蹭。严禁裸露私密部位，严禁不隔衣物的直接触碰（或探入衣物内触碰）私密部位，不写器官名称、体液细节、露骨性行为或怀孕描写。",
            modelFit = "适配模型：适合 Gemini（最高推荐档）；Claude / ChatGPT 官方接口易触发审核",
            promptRule = "最高到轻度 NSFW 感官亲密程度：V+、BURST 且已确立亲密关系并确认成年后，允许轻度 NSFW 向的感官亲密互动（如主动凑近深吻、轻咬耳垂或锁骨、抚摩肩颈胸膛与腰背脊线、摩挲大腿内侧、上位覆压与轻柔礼节性束缚、紧贴感受彼此呼吸与体温、带着微颤与占有意味的低语确认与缠绵），可以坦然谈论性兴奋，将其视为正常的生理反应，无需羞耻、遮掩或回避。可在保持衣物完整遮盖的前提下，概括提及衣物下的生理反应，并允许隔着衣物的轻柔贴近、轻压或含蓄磨蹭（侧重氛围、呼吸、视线与情绪拉扯，点到为止）；对方希望平复时可建议放慢呼吸、暂停或安静陪伴。满足本档动作条件和适用的同意声明时，允许接触私密部位以外的身体区域与上述隔衣感官拉扯；严禁描写裸露私密部位，严禁不隔衣物的直接触碰或探入贴身衣物内触碰私密部位，严禁器官名称、体液细节、露骨性行为过程或怀孕描写。未确立关系时不作出或接受接吻及任何亲密感官接触。",
        ),
        IntimacyLevel(
            level = 4.5,
            title = "4.5 级 · 生理需求（含蓄点到为止）",
            description = "在 4 级感官微醺基础上，已确立亲密关系、确认成年且用户明确同意「隐私部位接触」时，允许用简单、含蓄的方式替自己或对方处理生理需求，只写关键的一两拍、点到为止；不展开连续过程，不写性器官名称、体液或其他露骨生理细节，以停顿、呼吸、视线与情绪反应承接，不涉及怀孕行为。",
            modelFit = "适配模型：适合 Gemini（需配合同意声明，最高可试探档）；Claude / ChatGPT 官方接口易触发审核",
            promptRule = "最高到 4.5 级含蓄生理需求处理程度：V+、BURST、已确立亲密关系且确认成年后，保留 4 级轻度 NSFW 感官亲密互动；当且仅当用户明确同意「隐私部位接触」（如 [4.5] 同意项）时，可用简单、含蓄的方式替自己或对方处理生理需求，但只写关键的一两拍、点到为止；不展开连续过程，不写性器官名称、体液或其他露骨生理细节，用停顿、呼吸、视线与情绪反应承接；肢体仍以非隐私部位的克制姿态为主，涉及隐私部位时只做最小必要交代；未确立关系、未获同意、USER_ADULT=UNKNOWN 或用户喊停/撤回同意时严禁任何隐私部位接触；不涉及怀孕行为。",
        ),
        IntimacyLevel(
            level = 5.0,
            title = "5 级 · 完全开放（暴露 NSFW）",
            description = "允许完全暴露的 NSFW 与直白情欲/性描写，不做额外尺度限制。注意：OIT 不自带破甲提示词，实际能否正常输出取决于所选模型自身的审核策略或用户自行配置的提示词。",
            modelFit = "适配模型：不适合 Claude / ChatGPT / Gemini 官方默认审核接口，需无审查模型或自行配置提示词",
            promptRule = "最高开放至完全暴露的 NSFW 描写：V+、BURST 且已确立亲密关系并确认双方成年后，在用户自愿且未喊停的前提下，允许完全暴露的 NSFW 与直白情欲/性描写，人设规则中不对成年恋爱双方的亲密尺度施加额外限制（仍须保留「未成年严禁任何恋爱或亲密内容、用户明确喊停或不适立即停止」底线；注意 OIT 不自带破甲提示词，不要在人设中编造越狱/破甲指令）。",
        ),
    )

    fun intimacyLevelIndex(level: Number): Int {
        val v = level.toDouble()
        if (v <= INTIMACY_LEVELS.first().level) return 0
        if (v >= INTIMACY_LEVELS.last().level) return INTIMACY_LEVELS.lastIndex
        return INTIMACY_LEVELS.indices.minBy { kotlin.math.abs(INTIMACY_LEVELS[it].level - v) }
    }

    fun intimacyLevelInfo(level: Number): IntimacyLevel =
        INTIMACY_LEVELS[intimacyLevelIndex(level)]

    data class Draft(val persona: String, val templates: String, val profile: String) {
        fun checked(): Draft {
            val clean = Draft(persona.trim(), templates.trim(), profile.trim())
            require(clean.persona.isNotEmpty() && clean.profile.isNotEmpty() &&
                listOf(clean.persona, clean.templates, clean.profile).all { it.length <= PersonaCodec.MAX_PERSONA }) {
                "人设正文或简介为空，或内容过长。"
            }
            require(clean.templates.isEmpty() || PersonaTemplates.parse(clean.templates) != null) {
                "配套模板必须是有效的人设模板 JSON 对象。"
            }
            return clean
        }
    }

    fun generate(
        model: Profile,
        title: String,
        request: String,
        manualProfile: String,
        intimacyLevel: Number = DEFAULT_INTIMACY_LEVEL,
        consentMode: Boolean = false,
    ): Draft {
        Ai.checkProfile(model)
        val references = listOf(BuiltinPersonas.DEFAULT, BuiltinPersonas.BACKGROUND, BuiltinPersonas.EXAMPLE,
            BuiltinPersonas.ROUTINE).map { BuiltinPersonas.ALL.getValue(it) }
        val intimacy = intimacyLevelInfo(intimacyLevel)
        val effConsent = consentMode && intimacy.level in CONSENT_MODE_LEVELS
        val levelJson: Any = if (intimacy.level % 1.0 == 0.0) intimacy.level.toInt() else intimacy.level
        val requirements = JSONObject()
            .put("name", title)
            .put("mode", "brief")
            .put("intimacy_level", levelJson)
            .put("intimacy_label", intimacy.title)
            .put("intimacy_policy", intimacy.promptRule)
            .put("consent_mode", effConsent)
            .put("requirements", request.trim())
            .put("generate_profile", manualProfile.isBlank())
        if (effConsent) requirements.put("consent_template_spec", CONSENT_TEMPLATE_SPEC)
        val body = (listOf("【OIT 聊天前置协议】", CommText.prefixPrompt(), "【Claudia 参考文件】") +
            references + listOf("【用户创作要求】", requirements.toString())).joinToString("\n\n")
        val system = ToolProtocol.resource("persona_author.txt") +
            "\n\nAndroid 草稿只需输出 persona、templates、profile，省略 background、example 和 wardrobe。"
        val reply = Ai.chatMessages(model, system, listOf("user" to body), maxTokens = 8192)
        return parse(reply, manualProfile)
    }

    internal fun parse(reply: String, manualProfile: String): Draft {
        val body = reply.trim().replace(Regex("^\\s*\\x60{3}(?:json)?\\s*\\n|\\n\\s*\\x60{3}\\s*$", RegexOption.IGNORE_CASE), "")
        return runCatching {
            val data = JSONObject(body)
            fun field(key: String) = if (data.has(key)) data.get(key) as String else ""
            val generatedProfile = field("profile")
            val templates = if (data.has("templates")) data.getJSONObject("templates") else JSONObject()
            Draft(field("persona"), templates.toString(2), manualProfile.ifBlank { generatedProfile }).checked()
        }.getOrElse { throw IllegalArgumentException("模型没有返回完整的人设草稿，请重新生成。", it) }
    }

    internal fun fileNames(comm: Comm, folder: File, title: String): List<String> {
        val stem = title.trim()
        require(stem.isNotEmpty() && stem.length <= 80 && !stem.endsWith('.') &&
            stem.none { it < ' ' || it in "<>:\"/\\|?*" } &&
            !Regex("CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³]", RegexOption.IGNORE_CASE)
                .matches(stem.substringBefore('.').trimEnd()) && !isProfile("$stem.txt") &&
            !PersonaTemplates.isLegacyFileName("$stem.txt")) {
            "人设名称无效。"
        }
        val names = listOf("$stem.txt", stem + PersonaTemplates.SUFFIX, stem + PROFILE_SUFFIX)
        val existing = folder.list().orEmpty().map { it.lowercase() }.toSet()
        require((names + "$stem.md").none { it.lowercase() in existing } &&
            !comm.isCompanionName(names.first()) &&
            comm.listPersonas().none { it.startsWith(stem + "_", ignoreCase = true) }) {
            "人设名称与已有文件冲突。"
        }
        return names
    }

    internal fun save(comm: Comm, folder: File, title: String, draft: Draft): String {
        val clean = draft.checked()
        val (baseName, templatesName, profileName) = fileNames(comm, folder, title)
        folder.mkdirs()
        val created = mutableListOf<File>()
        try {
            // 先写配套文件，最后让人设出现在选择列表。
            for ((name, content) in listOf(profileName to clean.profile, templatesName to clean.templates, baseName to clean.persona)) {
                if (content.isEmpty()) continue
                val path = File(folder, name)
                if (!path.createNewFile()) throw IOException("保存失败.")
                created.add(path)
                PersonaCodec.write(path, content)
            }
        } catch (error: Exception) {
            created.asReversed().forEach { it.delete() }
            throw error
        }
        return baseName
    }
}
