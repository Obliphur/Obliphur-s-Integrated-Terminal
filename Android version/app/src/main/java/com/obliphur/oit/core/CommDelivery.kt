package com.obliphur.oit.core

/** 完整气泡的流式边界；仅将代码围栏外独占一行的分隔符当作消息边界。 */
internal class ReplyParts {
    companion object {
        private val messageBreak = Regex("^[ \\t]*(?:<\\s*oit[_-]message\\s*>|&lt;\\s*oit[_-]message\\s*&gt;)[ \\t]*$", RegexOption.IGNORE_CASE)
        fun split(text: String): List<String> = ReplyParts().feed(text, final = true)
    }

    private var tail = ""
    private val lines = ArrayList<String>()
    private var fence = ""

    fun feed(delta: String, final: Boolean = false): List<String> {
        tail += delta
        val incoming = tail.split('\n').toMutableList()
        tail = if (final) "" else incoming.removeAt(incoming.lastIndex)
        val out = ArrayList<String>()
        fun emit() {
            val (text, _) = CommText.stripIrony(lines.joinToString("\n").trim())
            if (text.isNotEmpty()) out.add(text)
            lines.clear()
        }
        for (line in incoming) {
            val stripped = line.trim()
            val marker = Regex("^(`{3,}|~{3,})").find(stripped)?.value
            if (marker != null) {
                if (fence.isEmpty()) fence = marker
                else if (marker[0] == fence[0] && marker.length >= fence.length && stripped.drop(marker.length).isBlank()) fence = ""
            }
            val cleanLine = line.trimEnd('\r')
            if (fence.isNotEmpty()) {
                lines.add(cleanLine)
                continue
            }
            if (messageBreak.matches(cleanLine)) {
                emit()
                continue
            }
            lines.add(cleanLine)
        }
        if (final) emit()
        return out
    }

}

/** 重试回复重放了已经显示的旧分段时返回跳过后的位置；未命中返回 -1。 */
internal fun replySentHit(sentParts: List<String>, skip: Int, part: String): Int {
    val text = part.trim()
    if (text.isEmpty()) return -1
    for (idx in maxOf(0, skip) until sentParts.size) {
        if (sentParts[idx].trim() == text) return idx + 1
    }
    return -1
}

/** 失败时已经真正显示（不再带 pendingReply）的文本分段，供下一轮重试去重。 */
internal fun replyDeliveredParts(batch: ReplyBatch?): List<String> =
    batch?.messages.orEmpty()
        .filter { it.pendingReply == null }
        .map { it.text.trim() }
        .filter { it.isNotEmpty() }

/** 仅当前请求持有的分条状态，旧请求在插话或切换对象后不能再入队。 */
internal class ReplyBatch(val epoch: Int, val source: Long, val after: Long) {
    var parser = ReplyParts()
    val messages = ArrayList<ChatMsg>()
    var cancelled = false
    var finished = false
    // 上一轮失败前已经显示的内容：重试时模型若从头重放，要跳过这些分段
    val sentParts = ArrayList<String>()
    var sentSkip = 0
    var sentDone = false
    var replayed = false
    var turn = 0
}
