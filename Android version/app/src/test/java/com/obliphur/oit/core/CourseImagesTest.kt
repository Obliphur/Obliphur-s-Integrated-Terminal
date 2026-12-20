package com.obliphur.oit.core

import com.obliphur.oit.ai.Ai
import com.obliphur.oit.ui.withAnswerImages
import org.junit.Assert.*
import org.junit.Test

class CourseImagesTest {
    @Test fun orderedImagesAndOnePrompt() {
        val images = listOf("GIF89a1".toByteArray(), "GIF89a2".toByteArray())
        for (protocol in listOf("openai", "anthropic", "gemini")) {
            val parts = withAnswerImages(images) {
                Ai.imageContent(protocol, requireNotNull(Ai.imageLocal.get()), "作答")
            }
            assertNull(Ai.imageLocal.get())
            assertEquals(3, parts.length())
            images.forEachIndexed { i, bytes ->
                assertTrue(parts.getJSONObject(i).toString().contains(java.util.Base64.getEncoder().encodeToString(bytes)))
            }
            assertEquals("作答", parts.getJSONObject(2).getString("text"))
        }
        assertTrue(runCatching { withAnswerImages(images) { error("发送失败") } }.isFailure)
        assertNull(Ai.imageLocal.get())
    }
}
