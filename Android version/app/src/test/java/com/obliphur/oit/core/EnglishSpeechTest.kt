package com.obliphur.oit.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class EnglishSpeechTest {
    private val course by lazy {
        val data = requireNotNull(javaClass.getResourceAsStream("/course_stage0.json")).bufferedReader().use { it.readText() }
        JSONObject(data).getJSONObject("english")
    }
    private val units get() = course.getJSONObject("units")

    @Test fun dictationHintsAndAudioAreSeparate() {
        var total = 0
        for (lesson in units.keys().asSequence().map { units.getJSONObject(it) } + course.getJSONObject("exam")) {
            for (section in listOf("guided_practice", "independent_tasks", "delayed_retests")) {
                val tasks = lesson.optJSONArray(section) ?: continue
                for (index in 0 until tasks.length()) {
                    val task = tasks.getJSONObject(index)
                    val media = task.optJSONObject("media") ?: continue
                    if (media.optString("type") != "tts") continue
                    val payload = media.getJSONObject("payload")
                    val text = payload.getString("text")
                    assertTrue(payload.getBoolean("hide_text"))
                    assertTrue(!task.optString("material").contains(text.trim()))
                    assertEquals(text.replace(Regex("\\s+"), " "), englishLines(text).joinToString(" ") { it.text })
                    total++
                }
            }
        }
        assertTrue(total >= 22)
    }

    private fun material(unit: String) = units.getJSONObject(unit).getJSONObject("demo").getString("material")

    @Test fun dialogueLabelsAreNotSpoken() {
        val first = englishLines(material("0.1"))
        assertEquals("Morning, Leo!", first.first().text)
        assertEquals("Maya", first[1].speaker)
        assertEquals(listOf("Maya", "Leo"), first.map { it.speaker }.distinct())
        assertTrue(first.any { "10:15" in it.text })
        val time = englishLines(material("0.8"))
        assertEquals(listOf("Lena", "Mark"), time.map { it.speaker }.distinct())
        assertTrue(time.any { "10:00 a.m. review" in it.text })
        assertTrue(time.any { "2:30 p.m. in Room B" in it.text })
        assertEquals("Notes: Meet Dr. Smith at 3.14.", englishLines("Notes: Meet Dr. Smith at 3.14. Next!").first().text)
    }

    @Test fun everyDemoPreservesAllTextAndOffsets() {
        for (id in units.keys()) {
            val text = material(id)
            val lines = englishLines(text)
            assertTrue(lines.size > 1)
            for (line in lines) assertTrue(text.startsWith(line.text, line.start))
            val noLabels = text.replace(Regex("(?m)^(Maya|Leo|Lena|Mark): "), "")
            assertEquals(noLabels.replace(Regex("\\s+"), " "), lines.joinToString(" ") { it.text })
        }
        assertTrue(englishLines(material("0.10")).last().text.endsWith("sloppy thinking."))
    }
}
