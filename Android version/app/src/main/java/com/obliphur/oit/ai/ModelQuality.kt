package com.obliphur.oit.ai

import org.json.JSONObject

/** 题目保存的难度和创新度同时用于批改与讲解。 */
internal fun practiceEffort(label: String, explain: Boolean, prompt: String): String {
    val score = Regex("[0-9]+").findAll(label).maxOfOrNull { it.value.toIntOrNull() ?: 0 }
        ?: when (label) { "基础" -> 25; "挑战" -> 80; else -> 50 }
    val index = when {
        score <= 30 -> 0
        score <= 50 -> 1
        score <= 70 -> if (explain) 2 else 1
        score <= 85 -> 2
        else -> 3
    }
    val boost = if (Regex("证明|求证|推导|复杂几何").containsMatchIn(prompt)) 1 else 0
    return listOf("medium", "high", "xhigh", "max")[minOf(index + boost, 3)]
}

internal fun Profile.applyEffort(body: JSONObject): JSONObject {
    val level = requestEffort
    if (level.isEmpty()) return body
    if (level == "default") {
        body.remove("thinking")
        body.remove("reasoning")
        body.optJSONObject("generationConfig")?.remove("thinkingConfig")
        return body
    }
    val name = model.lowercase()
    val tier = when (level) { "minimal", "low" -> "low"; "medium" -> "medium"; else -> "high" }
    val budget = when (tier) { "low" -> 1024; "medium" -> 4096; else -> 8192 }
    val top = level in listOf("max", "xhigh")
    when {
        protocol == "gemini" -> {
            val cfg = when {
                "gemini-2.5" in name -> JSONObject().put("thinkingBudget", budget)
                Regex("gemini[-_ /]*[34]").containsMatchIn(name) -> JSONObject().put("thinkingLevel",
                    if ("pro" in name && tier == "medium") "high" else tier)
                else -> return body
            }
            body.getJSONObject("generationConfig").put("thinkingConfig", cfg)
        }
        Ai.isDeepSeek(this) || Ai.familyOf(this) == "deepseek" -> {
            val ds = if (top) "max" else if (tier == "low") "low" else "high"
            if (protocol == "anthropic") body.put("reasoning", JSONObject().put("effort", ds))
            else {
                body.put("thinking", JSONObject().put("type", "enabled"))
                body.put("reasoning_effort", ds)
                body.remove("temperature")
            }
        }
        protocol == "openai" && Ai.isOpenAiReasoning(model) -> {
            body.remove("thinking")
            body.remove("temperature")
            body.remove("max_tokens")?.let { body.put("max_completion_tokens", it) }
            body.put("reasoning_effort", when {
                top && Regex("gpt-(5[.][2-9]|[6-9])").containsMatchIn(name) -> "xhigh"
                level == "minimal" && name in listOf("gpt-5", "gpt-5-mini", "gpt-5-nano") -> level
                else -> tier
            })
        }
        protocol == "anthropic" -> body.optJSONObject("thinking")?.let {
            if (it.optString("type") == "adaptive")
                body.put("output_config", JSONObject().put("effort", if (level == "max" && "opus" in name) "max" else tier))
            else {
                val available = body.getInt("max_tokens") - 512
                if (available < 1024) body.remove("thinking")
                else it.put("budget_tokens", minOf(budget, available))
            }
        }
    }
    return body
}
