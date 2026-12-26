package com.obliphur.oit.core

import org.json.JSONArray
import org.json.JSONObject
import java.util.ArrayDeque

/**
 * 跨章节知识依赖图与拓扑学习规划（纯本地 DAG 计算，0 模型调用），
 * 与桌面 course/knowledge_graph.py 口径一致。
 */
internal object KnowledgeGraph {
    data class Node(
        val id: String,
        val name: String,
        val prerequisites: List<String>,
        val dependents: List<String>,
    )

    data class Graph(
        val courseId: String,
        val nodes: Map<String, Node>,
        val topoOrder: List<String>,
        val danglingEdges: List<Pair<String, String>>,
        val cycleNodes: List<String>,
    )

    fun build(courseId: String, items: List<JSONObject>): Graph {
        val rawNodes = linkedMapOf<String, Pair<String, MutableList<String>>>()
        for (raw in items) {
            val id = raw.optString("id").ifBlank { raw.optString("unit_id") }.trim()
            if (id.isEmpty() || id in rawNodes) continue
            val name = raw.optString("name").ifBlank { raw.optString("title").ifBlank { id } }.trim()
            val prereqs = mutableListOf<String>()
            val arr = raw.optJSONArray("prerequisites")
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val p = arr.optString(i).trim()
                    if (p.isNotEmpty() && p !in prereqs) prereqs.add(p)
                }
            }
            rawNodes[id] = name to prereqs
        }

        val deps = rawNodes.keys.associateWith { mutableListOf<String>() }
        val dangling = mutableListOf<Pair<String, String>>()
        val validPrereqs = linkedMapOf<String, List<String>>()
        for ((id, info) in rawNodes) {
            val keep = mutableListOf<String>()
            for (p in info.second) {
                if (p in rawNodes) {
                    keep.add(p)
                    deps.getValue(p).add(id)
                } else {
                    dangling.add(id to p)
                }
            }
            validPrereqs[id] = keep
        }

        val nodes = rawNodes.mapValues { (id, info) ->
            Node(id, info.first, validPrereqs.getValue(id), deps.getValue(id))
        }
        val indeg = nodes.mapValues { it.value.prerequisites.size }.toMutableMap()
        val q = ArrayDeque<String>(indeg.filterValues { it == 0 }.keys.sorted())
        val topo = mutableListOf<String>()
        while (q.isNotEmpty()) {
            val cur = q.removeFirst()
            topo.add(cur)
            for (nxt in nodes.getValue(cur).dependents.sorted()) {
                val left = indeg.getValue(nxt) - 1
                indeg[nxt] = left
                if (left == 0) q.add(nxt)
            }
        }
        val cycles = nodes.keys.filter { it !in topo }.sorted()
        return Graph(courseId, nodes, topo, dangling, cycles)
    }

    fun upstream(graph: Graph, nodeId: String): List<String> {
        val root = graph.nodes[nodeId] ?: return emptyList()
        val seen = mutableSetOf<String>()
        val stack = ArrayDeque(root.prerequisites)
        while (stack.isNotEmpty()) {
            val cur = stack.removeLast()
            if (!seen.add(cur)) continue
            graph.nodes[cur]?.prerequisites?.forEach { stack.addLast(it) }
        }
        return graph.topoOrder.filter { it in seen }
    }

    fun downstream(graph: Graph, nodeId: String): List<String> {
        val root = graph.nodes[nodeId] ?: return emptyList()
        val seen = mutableSetOf<String>()
        val stack = ArrayDeque(root.dependents)
        while (stack.isNotEmpty()) {
            val cur = stack.removeLast()
            if (!seen.add(cur)) continue
            graph.nodes[cur]?.dependents?.forEach { stack.addLast(it) }
        }
        return graph.topoOrder.filter { it in seen }
    }

    fun recommendPlan(
        graph: Graph,
        completedIds: Set<String> = emptySet(),
        weakIds: Set<String> = emptySet(),
        goalId: String = "",
    ): JSONObject {
        val unknown = goalId.isNotEmpty() && goalId !in graph.nodes
        if (graph.nodes.isEmpty() || graph.cycleNodes.isNotEmpty() || graph.danglingEdges.isNotEmpty() || unknown) {
            return JSONObject().put("course_id", graph.courseId).put("goal_id", goalId).put("recommended_next", "")
                .put("unlocked", JSONArray()).put("blocked", JSONArray()).put("ordered_path", JSONArray())
                .put("error", if (unknown && graph.nodes.isNotEmpty()) "unknown_goal" else "invalid_graph")
        }
        val weak = weakIds.intersect(graph.nodes.keys)
        val scope = if (goalId.isNotEmpty() && goalId in graph.nodes) {
            upstream(graph, goalId).toSet() + goalId
        } else graph.nodes.keys
        val pending = graph.topoOrder.filter { it in scope && (it !in completedIds || it in weak) }
        val unlocked = mutableListOf<String>()
        val blocked = JSONArray()
        for (id in pending) {
            val node = graph.nodes.getValue(id)
            val missing = upstream(graph, id).filter { it !in completedIds || it in weak }
            if (missing.isNotEmpty()) {
                blocked.put(JSONObject().put("id", id).put("name", node.name).put("missing_prerequisites", JSONArray(missing)))
            } else {
                unlocked.add(id)
            }
        }
        val orderedUnlocked = unlocked.sortedWith(compareBy({ if (it in weak) 0 else 1 }, { graph.topoOrder.indexOf(it) }))
        val unlockedArr = JSONArray()
        for (id in orderedUnlocked) {
            val node = graph.nodes.getValue(id)
            unlockedArr.put(JSONObject().put("id", id).put("name", node.name).put("is_weak", id in weak).put("dependents_count", node.dependents.size))
        }
        return JSONObject()
            .put("course_id", graph.courseId)
            .put("goal_id", goalId)
            .put("recommended_next", orderedUnlocked.firstOrNull().orEmpty())
            .put("unlocked", unlockedArr)
            .put("blocked", blocked)
            .put("ordered_path", JSONArray(pending.map { id ->
                JSONObject().put("id", id).put("name", graph.nodes.getValue(id).name).put("is_weak", id in weak)
            }))
    }
}
