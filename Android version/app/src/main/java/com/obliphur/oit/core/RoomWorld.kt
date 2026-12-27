package com.obliphur.oit.core

/** 只读空间快照。旧端、未知版本和不完整场景沿用原位置标签，不回写存档。 */
internal data class RoomWorld(
    val roomId: String, val revision: String, val roomMetres: Double,
    val actors: Map<String, Pose>, val companions: Map<String, List<Double>>, val partyBlocked: Boolean
) {
    data class Appearance(val model: String, val layers: Set<String>, val expression: String, val missing: Boolean)

    data class Pose(
        val anchor: List<Double>, val facing: List<Double>, val posture: String,
        val activity: String, val furnitureId: String?, val slotId: String?,
        val contacts: Map<String, List<Double>>, val workingHands: Set<String>, val appearance: Appearance? = null
    )

    /** 四向观察只产生视图副本。触屏先撤销平移和缩放，再由 floorPoint 还原落点。 */
    data class Camera(val quarter: Int) {
        private fun turn(p: List<Double>, q: Int, origin: Double): List<Double> {
            val x = p[0]
            val y = p[1]
            return when (q and 3) {
                1 -> listOf(origin - y, x)
                2 -> listOf(origin - x, origin - y)
                3 -> listOf(y, origin - x)
                else -> listOf(x, y)
            } + p.drop(2)
        }

        fun view(p: Pose) = p.copy(anchor = turn(p.anchor, quarter, 1.0),
            facing = turn(p.facing, quarter, 0.0),
            contacts = p.contacts.mapValues { turn(it.value, quarter, 1.0) })

        fun floorPoint(sx: Double, sy: Double): List<Double>? {
            val u = (sx - 410) / 320
            val v = (sy - 164) / 168
            return turn(listOf((u + v) / 2, (v - u) / 2), -quarter, 1.0)
                .takeIf { xy -> xy.all { it in 0.0..1.0 } }
        }
    }

    companion object {
        private fun appearance(id: String, raw: Any?): Appearance? {
            val look = raw as? Map<*, *> ?: return null
            val model = look["model"] as? String ?: return null
            if (model !in setOf("claudia", "charlotte", "gemina", "user") ||
                (if (id == "user") id else id.removeSuffix(".txt").lowercase()) != model) return null
            val layers = look["layers"] as? List<*> ?: return null
            return Appearance(model, layers.map { it as? String ?: return null }.toSet(),
                look["expression"] as? String ?: return null, look["missing"] as? Boolean ?: return null)
        }

        private fun vector(value: Any?, size: Int): List<Double>? {
            val list = value as? List<*> ?: return null
            if (list.size != size) return null
            return list.map { (it as? Number)?.toDouble()?.takeIf(Double::isFinite) ?: return null }
        }

        fun read(world: Map<*, *>?, expectedRoom: String): RoomWorld? {
            if (world == null || (world["version"] as? Number)?.toDouble() != 1.0 ||
                world["room_id"] != expectedRoom || expectedRoom.isBlank() ||
                (world["issues"] as? List<*>)?.isEmpty() != true) return null
            val revision = world["revision"] as? String ?: return null
            val scale = (world["room_m"] as? Number)?.toDouble() ?: return null
            if (revision.isBlank() || !scale.isFinite() || scale <= 0) return null
            val furniture = world["furniture"] as? Map<*, *> ?: return null
            val actors = world["actors"] as? Map<*, *> ?: return null
            val poses = mutableMapOf<String, Pose>()
            for ((key, value) in actors) {
                val id = key as? String ?: return null
                val row = value as? Map<*, *> ?: return null
                val anchor = vector(row["anchor"], 3) ?: return null
                if (anchor[0] !in 0.0..1.0 || anchor[1] !in 0.0..1.0 || anchor[2] < 0) return null
                val facing = vector(row["facing"], 2) ?: return null
                val loc = row["location"] as? Map<*, *> ?: return null
                val fid = loc["furniture_id"] as? String
                val sid = loc["slot_id"] as? String
                when (loc["kind"]) {
                    "floor" -> if (fid != null || sid != null || anchor[2] != 0.0) return null
                    "support" -> {
                        if (fid == null || sid == null) return null
                        val item = furniture[fid] as? Map<*, *> ?: return null
                        val slots = item["slots"] as? Map<*, *> ?: return null
                        if ((slots[sid] as? Map<*, *>)?.get("type") != "seat") return null
                    }
                    else -> return null
                }
                val touch = row["contacts"] as? Map<*, *>
                val points = mutableMapOf<String, List<Double>>()
                for ((name, xyz) in touch?.get("points") as? Map<*, *> ?: emptyMap<Any,Any>()) {
                    if (name !is String) return null
                    points[name] = vector(xyz, 3) ?: return null
                }
                val hands = (touch?.get("working") as? List<*>)?.map {
                    if (it != "left" && it != "right") return null
                    it.toString()
                }?.toSet().orEmpty()
                poses[id] = Pose(anchor, facing, row["posture"] as? String ?: return null,
                    row["activity"] as? String ?: return null, fid, sid, points, hands, appearance(id, row["appearance"]))
            }
            val companions = mutableMapOf<String, List<Double>>()
            val offsets = world["companions"] ?: emptyMap<String, Any>()
            if (offsets !is Map<*, *>) return null
            for ((id, delta) in offsets) {
                if (id !is String || id == "user" || id !in poses || "user" !in poses) return null
                companions[id] = vector(delta, 2) ?: return null
            }
            val blocked = world["party_blocked"] ?: false
            if (blocked !is Boolean) return null
            return RoomWorld(expectedRoom, revision, scale, poses, companions, blocked)
        }
    }
}
