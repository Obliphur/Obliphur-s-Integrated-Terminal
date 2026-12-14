package com.obliphur.oit.core

import com.obliphur.oit.OitApp

internal val visualBlock = Regex("""(?ms)^```oit[ \t]*\r?\n(.*?)^```[ \t]*\r?$""")

internal fun outsideVisuals(text: String, transform: (String) -> String): String = buildString {
    var start = 0
    for (block in visualBlock.findAll(text)) {
        append(transform(text.substring(start, block.range.first)))
        append(block.value)
        start = block.range.last + 1
    }
    append(transform(text.substring(start)))
}

internal val visualGuide by lazy {
    OitApp.instance.assets.open("guide.txt").bufferedReader().use { it.readText().trim() }
}
