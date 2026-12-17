package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import java.math.BigDecimal

/** 把配套 JSON 转成既有解析器使用的内部文本；不写回磁盘。 */
object PersonaTemplates {
    const val SUFFIX = "_templates.json"

    fun isFileName(name: String): Boolean = name.length > SUFFIX.length && name.endsWith(SUFFIX, ignoreCase = true)

    fun isLegacyFileName(name: String): Boolean {
        val lower = name.lowercase()
        return listOf("_templates.txt", "_templates.md", "_routine.txt", "_routine.md").any {
            lower.endsWith(it)
        }
    }

    private val blockName = Regex("[a-z][a-z0-9_]*(?::[a-z][a-z0-9_]*)*")
    private val fieldNameDelimiters = ":：[]"
    private val lineBreaks = "\r\n\u000B\u000C\u001C\u001D\u001E\u0085\u2028\u2029"

    internal data class Compiled(val schedule: String = "", val timing: String = "", val rules: String = "")

    /** 空白或不符合结构的 JSON 不提供任何规则，不尝试解析为旧格式。 */
    fun rules(json: String): String = parse(json)?.rules.orEmpty()

    internal fun parse(json: String): Compiled? = runCatching { compile(json) }.getOrNull()

    private fun line(value: String): String {
        require(value.isNotBlank() && value.none { it in lineBreaks || it == '\u0000' })
        return value.trim()
    }

    private fun lines(value: JSONArray): List<String> = List(value.length()) { line(value.get(it) as String) }

    private fun fields(value: JSONObject): List<String> = value.keys().asSequence().map { key ->
        val text = when (val field = value.get(key)) {
            is String -> line(field)
            is Number -> BigDecimal(field.toString()).stripTrailingZeros().let {
                if (it.scale() in -400..400) it.toPlainString() else it.toString()
            }
            else -> throw IllegalArgumentException("模板字段须为字符串或数字")
        }
        require(key.none { it in fieldNameDelimiters })
        "${line(key)}:${line(text)}"
    }.toList()

    private fun compile(json: String): Compiled {
        require(json.codePointCount(0, json.length) <= PersonaCodec.MAX_PERSONA)
        val source = json.removePrefix("\uFEFF")
        val tokener = JSONTokener(source)
        val data = tokener.nextValue() as JSONObject
        require(tokener.nextClean() == '\u0000' && '\u0000' !in source)
        require(data.keys().asSequence().all { it == "schedule" || it == "settings" || it == "blocks" })
        val schedule = if (data.has("schedule")) lines(data.getJSONArray("schedule")) else emptyList()
        val settings = if (data.has("settings")) fields(data.getJSONObject("settings")) else emptyList()
        val blocks = if (data.has("blocks")) data.getJSONObject("blocks") else JSONObject()
        val compiled = buildList {
            addAll(schedule)
            addAll(settings)
            for (name in blocks.keys()) {
                require(blockName.matches(name))
                val body = when (val section = blocks.get(name)) {
                    is JSONObject -> fields(section)
                    is JSONArray -> lines(section)
                    else -> throw IllegalArgumentException("模板区块须为对象或行数组")
                }
                add("[$name]")
                addAll(body)
                add("[/$name]")
            }
        }
        return Compiled(schedule.joinToString("\n"), (schedule + settings).joinToString("\n"), compiled.joinToString("\n"))
    }
}
