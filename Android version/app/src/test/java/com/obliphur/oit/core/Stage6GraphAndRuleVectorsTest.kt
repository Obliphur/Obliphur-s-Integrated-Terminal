package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/** 校验双端共享网络规则 JSON 向量与跨章节知识依赖图。 */
class Stage6GraphAndRuleVectorsTest {
    private fun findVectorsFile(): File {
        var dir: File? = File(System.getProperty("user.dir") ?: ".").absoluteFile
        repeat(6) {
            if (dir == null) return@repeat
            val cand = File(dir, "defaults/net_rule_vectors.json")
            if (cand.isFile) return cand
            dir = dir?.parentFile
        }
        error("未找到 defaults/net_rule_vectors.json (cwd=${System.getProperty("user.dir")})")
    }

    @Test fun sharedNetRuleVectorsMatchDesktop() {
        val data = JSONObject(findVectorsFile().readText(Charsets.UTF_8))
        val listsObj = data.getJSONObject("lists")
        val lists = RuleKeys.ALL.associateWith { key ->
            val arr = listsObj.optJSONArray(key) ?: JSONArray()
            (0 until arr.length()).map { arr.getString(it) }
        }
        val snap = RuleSnap(lists, 1L)
        val cases = data.getJSONArray("cases")
        assertTrue(cases.length() >= 8)
        for (i in 0 until cases.length()) {
            val c = cases.getJSONObject(i)
            val got = snap.decide(c.getString("host"), c.getBoolean("online"), c.getString("mode"))
            val expected = c.getBoolean("allow") to c.getString("reason")
            assertEquals("向量 ${c.getString("name")} 不匹配", expected, got)
        }
    }

    @Test fun knowledgeGraphDetectsCyclesAndPlansPath() {
        val g = KnowledgeGraph.build(
            "oep",
            listOf(
                JSONObject().put("id", "M01").put("name", "集合").put("prerequisites", JSONArray()),
                JSONObject().put("id", "M02").put("name", "不等式").put("prerequisites", JSONArray(listOf("M01"))),
                JSONObject().put("id", "M03").put("name", "函数").put("prerequisites", JSONArray(listOf("M01", "M02"))),
                JSONObject().put("id", "M04").put("name", "三角").put("prerequisites", JSONArray(listOf("M03"))),
            ),
        )
        assertTrue(g.danglingEdges.isEmpty() && g.cycleNodes.isEmpty())
        assertEquals(listOf("M01", "M02", "M03"), KnowledgeGraph.upstream(g, "M04"))
        assertEquals(listOf("M02", "M03", "M04"), KnowledgeGraph.downstream(g, "M01"))

        val p1 = KnowledgeGraph.recommendPlan(g, completedIds = emptySet(), goalId = "M04")
        assertEquals("M01", p1.getString("recommended_next"))
        val p2 = KnowledgeGraph.recommendPlan(g, completedIds = setOf("M01", "M02", "M03"), weakIds = setOf("M02"), goalId = "M04")
        assertEquals("M02", p2.getString("recommended_next"))

        val bad = KnowledgeGraph.build(
            "t",
            listOf(
                JSONObject().put("id", "A").put("prerequisites", JSONArray(listOf("B"))),
                JSONObject().put("id", "B").put("prerequisites", JSONArray(listOf("A"))),
                JSONObject().put("id", "C").put("prerequisites", JSONArray(listOf("NOPE"))),
            ),
        )
        assertEquals(2, bad.cycleNodes.size)
        assertEquals(1, bad.danglingEdges.size)
        assertEquals("invalid_graph", KnowledgeGraph.recommendPlan(bad).getString("error"))
        assertEquals("unknown_goal", KnowledgeGraph.recommendPlan(g, goalId = "unknown").getString("error"))
        assertEquals(1, p2.getJSONArray("unlocked").length())
        assertTrue(KnowledgeGraph.build("self", listOf(JSONObject().put("id", "a")
            .put("prerequisites", JSONArray().put("a")))).cycleNodes.isNotEmpty())

        fun ev(i: Int, passed: Boolean = true) = JSONObject().put("question_id", "q$i").put("chapter_id", "M01")
            .put("course_id", "oep").put("effective_mode", "test").put("submitted_at", i).put("passed", passed)
        fun run(vararg rows: JSONObject) = AdaptivePlanner.plan(g, emptyMap(), rows.toList(), "M04")
        assertEquals("learn", run().getString("action"))
        assertEquals("resume", AdaptivePlanner.plan(g, mapOf("M01" to AdaptivePlanner.Progress(0, 2, true)),
            emptyList(), "M04").getString("action"))
        assertEquals("verify", run(ev(1), ev(1)).getString("action"))
        assertEquals("M01", run(ev(1, false), ev(2)).getString("recommended_next"))
        assertEquals("M02", run(ev(1), ev(2)).getString("recommended_next"))
        assertEquals("diagnose", run(ev(1), ev(2, false)).getString("action"))
        assertEquals("repair", run(ev(1, false), ev(2, false)).getString("action"))
        assertEquals("learn", run(ev(1), ev(1).put("rev", 2).put("voided", true),
            ev(2).put("assisted", true), ev(3).put("hint_count", 1), ev(4).put("converted_to_practice", true)).getString("action"))
        val parts = (0..4).map { ev(6).put("part_count", 5).put("part_index", it) }
        assertEquals(1, run(*parts.toTypedArray()).getJSONObject("states").getJSONObject("M01").getInt("samples"))
        assertEquals("learn", run(parts.first()).getString("action"))
        assertEquals("transfer", run(ev(1).put("context_tag", "c1"), ev(2).put("context_tag", "c2"), ev(3))
            .getJSONObject("states").getJSONObject("M01").getString("state"))
    }

    @Test fun planRealCourses() {
        val dir = java.nio.file.Files.createTempDirectory("oit-plan-").toFile()
        try {
            val store = CourseProgressStore(dir)
            val counts = mapOf("oep" to 18, "physics" to 16, "chemistry" to 12, "biology" to 8,
                "chinese" to 6, "gaokao_english" to 6, "english" to 10, "music" to 10, "literature" to 8)
            for ((cid, count) in counts) {
                val result = AdaptivePlanner.coursePlan(cid, store)
                assertEquals(cid, count, result.getJSONObject("states").length())
                assertTrue(cid, result.getString("recommended_next").isNotBlank())
            }
        } finally {
            dir.deleteRecursively()
        }
    }
}
