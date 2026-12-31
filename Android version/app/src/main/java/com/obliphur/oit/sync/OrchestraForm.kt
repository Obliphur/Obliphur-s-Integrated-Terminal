package com.obliphur.oit.sync

import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.time.LocalDate
import java.time.LocalTime

internal data class OrchestraField(
    val id: String, val label: String, val type: String, val required: Boolean,
    val options: List<String>, val initial: Any?, val min: String?, val max: String?,
    val link: URI?, val depends: String?, val expected: Any?,
)

internal data class OrchestraAnswers(val visible: List<OrchestraField>, val values: JSONObject, val error: String?)

internal data class OrchestraForm(val id: String, val title: String, val fields: List<OrchestraField>) {
    companion object {
        private val types = setOf("text", "textarea", "number", "select", "multi", "boolean", "date", "time",
            "file", "directory", "link", "login")
        private val secret = Regex("密码|口令|验证码|密钥|令牌|私钥|助记词|password|passcode|cookie|secret|api[ _-]?key|(?:access|refresh)[ _-]?token|\\botp\\b", RegexOption.IGNORE_CASE)

        private val credential = Regex("""-----BEGIN [\w ]*PRIVATE KEY|\bBearer\s+\S+|\bsk-[\w-]{16,}|(?:token|cookie|password|passwd|api[_-]?key|secret|密码|验证码)\s*[:=：]""", RegexOption.IGNORE_CASE)

        // 手机在发起系统浏览器意图前独立核对入口；不接受本机地址或带凭据的跳转。
        private fun publicSite(url: String): URI {
            require(url.length <= 512 && Regex("https://[A-Za-z0-9.-]+(?::443)?(?:/[A-Za-z0-9._~/-]*)?").matches(url))
            val uri = URI(url)
            val host = requireNotNull(uri.host).lowercase()
            val labels = host.split('.')
            require(host.length <= 253 && labels.size >= 2 && labels.last().matches(Regex("[a-z]{2,}")) &&
                labels.last() !in setOf("local", "internal", "localhost", "home", "lan", "arpa") &&
                labels.all { !it.startsWith("xn--") && it.length in 1..63 && !it.startsWith('-') && !it.endsWith('-') })
            val path = uri.rawPath.orEmpty()
            require(path.split('/').none { it == "." || it == ".." || it.length > 64 } &&
                !Regex("/(?:token|secret|key|reset|callback)/|//|[A-Za-z0-9_-]{32,}", RegexOption.IGNORE_CASE).containsMatchIn(path) &&
                !credential.containsMatchIn(url))
            return uri
        }

        fun parse(json: JSONObject): OrchestraForm {
            val seen = mutableSetOf<String>()
            val fields = json.getJSONArray("fields")
            require(fields.length() in 1..16 && !secret.containsMatchIn(json.getString("title")))
            return OrchestraForm(json.getString("id").also { require(it.isNotBlank()) }, json.getString("title"),
                List(fields.length()) { i ->
                    val item = fields.getJSONObject(i)
                    val id = item.getString("id")
                    val label = item.getString("label")
                    val type = item.getString("type")
                    val condition = item.optJSONObject("when")
                    val depends = condition?.getString("field")
                    require(depends == null || depends in seen)
                    require(id.isNotBlank() && seen.add(id) && type in types && !secret.containsMatchIn("$id $label"))
                    val link = if (type == "link" || type == "login") publicSite(item.getString("url")) else null
                    val initial = when (val v = item.opt("default")) {
                        is JSONArray -> List(v.length()) { v.getString(it) }
                        null, JSONObject.NULL -> null
                        else -> v
                    }
                    val options = item.optJSONArray("options")?.let { opts -> List(opts.length()) { opts.getString(it) } }.orEmpty()
                    if (type == "select" || type == "multi") require(options.isNotEmpty())
                    val min = item.opt("min")?.toString()
                    val max = item.opt("max")?.toString()
                    if (type == "number") require(listOfNotNull(min, max).all { it.toDoubleOrNull()?.isFinite() == true })
                    OrchestraField(id, label, type, item.optBoolean("required", true), options,
                        if (link == null) initial else null, min, max,
                        link, depends, condition?.get("value"))
                })
        }
    }

    /** 仅回传可见且有值的字段；不把用户打开网页当作确认，电脑端仍会重新验证。 */
    fun answers(draft: Map<String, Any>): OrchestraAnswers {
        val visible = mutableListOf<OrchestraField>()
        val values = JSONObject()
        var error: String? = null
        for (f in fields) {
            if (f.depends != null) {
                val v = values.opt(f.depends)
                val matches = when {
                    v is JSONArray -> (0 until v.length()).any { v.get(it) == f.expected }
                    v is Number && f.expected is Number -> v.toDouble() == f.expected.toDouble()
                    else -> v != null && v == f.expected
                }
                if (!matches) continue
            }
            visible.add(f)
            val raw = draft[f.id] ?: f.initial
            val text = raw?.toString()?.trim().orEmpty()
            if (text.isEmpty() || raw is List<*> && raw.isEmpty() || f.link != null && raw != true) {
                if (f.required && error == null) error = "请填写${f.label}"
                continue
            }
            if (raw is String && credential.containsMatchIn(raw)) {
                if (error == null) error = "请勿提交登录凭据"
                continue
            }
            val value: Any? = when (f.type) {
                "boolean", "login", "link" -> raw as? Boolean
                "select" -> raw.takeIf { it in f.options }
                "multi" -> (raw as? List<*>)?.takeIf { row -> row.all { it in f.options } }?.let { JSONArray(it) }
                "number" -> (text.toLongOrNull() ?: text.toDoubleOrNull())?.takeIf { n ->
                    kotlin.math.abs(n.toDouble()) <= 9_007_199_254_740_991.0 && (f.min == null || n.toDouble() >= f.min.toDouble()) &&
                        (f.max == null || n.toDouble() <= f.max.toDouble())
                }
                "date", "time" -> text.takeIf {
                    val valid = runCatching {
                        if (f.type == "date") require(text.length == 10 && LocalDate.parse(text).year > 0)
                        else require(text.length == 5 && LocalTime.parse(text).second == 0)
                    }.isSuccess
                    valid && (f.min == null || text >= f.min) && (f.max == null || text <= f.max)
                }
                else -> text.takeIf { text.codePointCount(0, text.length) <= if (f.type == "textarea") 4000 else 512 }
            }
            if (value != null) values.put(f.id, value) else if (error == null) error = "请检查${f.label}"
        }
        return OrchestraAnswers(visible, values, error)
    }
}
