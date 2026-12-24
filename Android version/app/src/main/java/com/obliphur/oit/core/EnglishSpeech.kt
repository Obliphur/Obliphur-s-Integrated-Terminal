package com.obliphur.oit.core

/** 偏移只用于示范原文高亮，送到系统语音的始终是去掉行首标签的正文。 */
internal data class EnglishLine(val speaker: String, val text: String, val start: Int)

private val speakerTag = Regex("""^(?:[A-Z][a-zA-Z'-]{0,30}|Speaker \d+)[:：]\s*""")
private val sentenceEnd = Regex("""[.!?]+[”’"')]*(?=\s|$)""")
private val shortForm = Regex("""(?i)(?:^|\s)(?:mr|mrs|ms|dr|prof|st|(?:[a-z]\.)+[a-z])\.$""")

internal fun englishLines(source: String): List<EnglishLine> = buildList {
    val rows = Regex("""[^\r\n]+""").findAll(source).toList()
    val tags = rows.map { speakerTag.find(it.value.trimStart())?.value }
    // 单独的 Notes: 等标题不能据此判断为对话。时间、正文里的称呼也不参与识别。
    val dialogue = tags.filterNotNull().map { it.trim() }.distinct().size > 1
    rows.forEachIndexed { index, row ->
        val trimmed = row.value.trim()
        val tag = if (dialogue) tags[index].orEmpty() else ""
        val speaker = tag.trim().trimEnd(':', '：')
        val line = trimmed.drop(tag.length)
        val offset = row.range.first + row.value.indexOf(trimmed) + tag.length
        var start = 0
        fun emit(end: Int) {
            while (start < end && line[start].isWhitespace()) start++
            if (start < end) add(EnglishLine(speaker, line.substring(start, end), offset + start))
            start = end
        }
        for (match in sentenceEnd.findAll(line)) {
            val end = match.range.last + 1
            if (end < line.length && shortForm.containsMatchIn(line.substring(start, end))) continue
            emit(end)
        }
        emit(line.length)
    }
}
