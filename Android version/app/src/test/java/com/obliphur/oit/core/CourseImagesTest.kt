package com.obliphur.oit.core

import com.obliphur.oit.ai.Ai
import com.obliphur.oit.ai.AiConfig
import com.obliphur.oit.ai.Profile
import com.obliphur.oit.ui.parseCourseQuestion
import com.obliphur.oit.ui.prepareQuestionImages
import com.obliphur.oit.ui.questionImageModels
import com.obliphur.oit.ui.reviewedQuestionImage
import com.obliphur.oit.ui.withAnswerImages
import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import org.junit.Assert.*
import org.junit.Test

class CourseImagesTest {
    @Test fun questionReviewUsesConfiguredRolesOnly() {
        val dir = Files.createTempDirectory("oit").toFile()
        try {
            val config = AiConfig(File(dir, "ai_config.json"))
            val local = Profile("custom", "http://localhost", "openai", "test", "")
            config.profiles["draw"] = local.copy(model = "gpt-image-1")
            config.profiles["see"] = local
            config.profiles["mark"] = local.copy(model = "grader")
            config.provider = "draw"
            val settings = JSONObject().put("image_generator", "draw")
            assertNull(questionImageModels(config, settings))
            config.assignTask("ocr", "see")
            assertEquals("see", questionImageModels(config, settings)?.reviewer?.configId)
            settings.put("grade", "mark")
            assertEquals("mark", questionImageModels(config, settings)?.reviewer?.configId)
            assertNull(questionImageModels(config, settings.put("image_generator", "missing")))
        } finally { dir.deleteRecursively() }
    }

    @Test fun noAccidentalTextDeliveryForMissingFigures() {
        val plain = parseCourseQuestion("计算 {1+2} 的值。")
        assertEquals(0, prepareQuestionImages(listOf(plain), null, "practice").single().length())
        for (raw in listOf("如下图所示，判断电流方向。", "{\"image_prompt\":", "{\"stem\":\"看下图\",\"image_prompt\":\"\"}")) {
            assertTrue(runCatching { parseCourseQuestion(raw) }.isFailure)
        }
        val question = parseCourseQuestion(JSONObject().put("stem", "读下图").put("image_prompt", "电路图"))
        assertTrue(runCatching { prepareQuestionImages(listOf(question), null, "course") }.isFailure)
    }

    @Test fun reviseAndReviewBeforeReturningImage() {
        val question = parseCourseQuestion("""{"stem":"读下图","image_prompt":"电路图","image_caption":"图一"}""")
        val draws = mutableListOf<Pair<String, String>>()
        val reviewed = mutableListOf<Int>()
        val bytes = reviewedQuestionImage(question, { prompt, ratio ->
            draws.add(prompt to ratio)
            byteArrayOf(draws.size.toByte())
        }) { candidate, text ->
            reviewed.add(candidate.single().toInt())
            assertTrue(text.contains("读下图") && text.contains("图一"))
            if (reviewed.size == 1) """{"approved":false,"correction":"放大主体","aspect_ratio":"1:1"}"""
            else """{"approved":true,"observed":"中央电路图，标注清晰"}"""
        }
        assertEquals(listOf(1, 2), reviewed)
        assertEquals(listOf("4:3", "1:1"), draws.map { it.second })
        assertTrue(draws.first().first.contains("紧凑构图") && draws.last().first.contains("放大主体"))
        assertArrayEquals(byteArrayOf(2), bytes)
    }

    @Test fun rejectUnverifiedImagesWithoutInfiniteRedraw() {
        val q = parseCourseQuestion("""{"stem":"读下图","image_prompt":"电路图"}""")
        for (verdict in listOf("未看到图", """{"approved":"true","observed":"电路图"}""", """{"approved":true}""",
            """{"approved":false,"correction":"缩小边距"}""")) {
            var calls = 0
            assertTrue(runCatching {
                reviewedQuestionImage(q, { _, _ -> byteArrayOf(1) }) { _, _ -> calls++; verdict }
            }.isFailure)
            assertEquals(if (verdict.contains("缩小边距")) 2 else 1, calls)
        }
    }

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
