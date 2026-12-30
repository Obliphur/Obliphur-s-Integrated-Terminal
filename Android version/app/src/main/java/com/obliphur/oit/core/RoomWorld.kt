package com.obliphur.oit.core

/** 只读空间快照。旧端、未知版本和不完整场景沿用原位置标签，不回写存档。 */
internal data class RoomWorld(
    val roomId: String, val revision: String, val roomMetres: Double,
    val actors: Map<String, Pose>, val companions: Map<String, List<Double>>, val partyBlocked: Boolean
) {
    data class Appearance(
        val model: String, val layers: Set<String>, val expression: String, val missing: Boolean,
        val visuals: List<Visual> = emptyList()
    )

    /** 仅保留桌面端投影出的可见单品，按衣层顺序读取；不根据名称推断穿着。 */
    data class Visual(
        val id: String, val part: String, val slot: String, val color: String,
        val template: String?, val trimColor: String?, val material: String?, val pattern: String?,
        val length: Double?, val design: Design?, val closure: String?, val partial: Boolean,
        val fallback: Boolean, val v: Int = 1
    )

    data class Design(
        val name: String, val color: String, val cut: String?, val measures: Map<String, Int>,
        val front: List<Panel>, val back: List<Panel>
    )
    data class Panel(val color: String, val coordinates: List<Int>)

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
        private val parts = setOf("head", "face", "body", "arms", "hands", "lower_body", "feet", "external")
        private val designSlots = setOf("top_style", "outer_style", "bottom_style", "headwear", "neckwear", "accessory")
        private val slots = designSlots + setOf("sleeve_style", "shoe_style", "socks", "wristwear", "gloves", "bag")
        private val itemId = Regex("[A-Za-z0-9_.-]{1,64}")
        private val token = Regex("[a-z][a-z0-9_]{0,31}")
        private val designName = Regex("""[\p{L}\p{N}_ ·，。、（）「」『』《》—–-]{1,24}""")
        private val hex = Regex("#[0-9a-fA-F]{6}")
        private fun color(raw: Any?) = (raw as? String)?.takeIf(hex::matches)?.lowercase()
        private fun number(raw: Any?, max: Int): Int? {
            val value = (raw as? Number)?.toDouble() ?: return null
            return value.toInt().takeIf { it in 0..max && it.toDouble() == value }
        }

        private fun panels(raw: Any?): List<Panel>? {
            val rows = raw as? List<*> ?: return null
            if (rows.size !in 1..12) return null
            return rows.map { entry ->
                val row = entry as? List<*> ?: return null
                if (row.size !in 7..33 || row.size % 2 == 0) return null
                Panel(color(row[0]) ?: return null, row.drop(1).mapIndexed { i, n ->
                    number(n, if (i % 2 == 0) 20 else 16) ?: return null
                })
            }
        }

        // 版型由公共协议校验；此处仅复制有界的数值和裁片，不透传未知对象。
        private fun design(raw: Any?, slot: String): Design? {
            val row = raw as? Map<*, *> ?: return null
            if (slot !in designSlots || (row["slot"] ?: "top_style") != slot) return null
            val name = (row["name"] as? String)?.trim()?.takeIf(designName::matches) ?: return null
            val measures = mutableMapOf<String, Int>()
            for (key in listOf("waist", "hem", "length", "opening", "radius", "rim")) {
                if (key in row) measures[key] = number(row[key], 21) ?: return null
            }
            val frontOnly = slot == "neckwear" || slot == "accessory"
            return Design(name, color(row["color"]) ?: return null, (row["cut"] as? String)?.takeIf(token::matches),
                measures, panels(row["front"]) ?: return null, if (frontOnly) emptyList() else panels(row["back"]) ?: return null)
        }

        private fun visual(raw: Any?): Visual? {
            val row = raw as? Map<*, *> ?: return null
            if ((row["v"] as? Number)?.toDouble() != 1.0) return null
            val id = (row["id"] as? String)?.takeIf(itemId::matches) ?: return null
            val part = (row["part"] as? String)?.takeIf { it in parts } ?: return null
            val slot = (row["slot"] as? String)?.takeIf { it in slots } ?: return null
            fun label(key: String) = (row[key] as? String)?.takeIf(token::matches)
            return Visual(id, part, slot, color(row["color"]) ?: return null,
                label("template"), color(row["trim_color"]), label("material"), label("pattern"),
                (row["length"] as? Number)?.toDouble()?.takeIf { it in 0.0..1.0 }, design(row["design"], slot),
                label("closure")?.takeIf { it == "open" || it == "closed" },
                row["partial"] == true, row["fallback"] == true)
        }

        private fun appearance(id: String, raw: Any?): Appearance? {
            val look = raw as? Map<*, *> ?: return null
            val model = look["model"] as? String ?: return null
            if (model !in setOf("claudia", "charlotte", "gemina", "user") ||
                (if (id == "user") id else id.removeSuffix(".txt").lowercase()) != model) return null
            val layers = look["layers"] as? List<*> ?: return null
            // 与衣柜每个部位至多 80 件的上限一致。坏单品不改变旧版衣层及姿势。
            val visuals = (look["visuals"] as? List<*>).orEmpty().asSequence()
                .take(parts.size * 80).mapNotNull(::visual).distinctBy { it.id }.toList()
            return Appearance(model, layers.map { it as? String ?: return null }.toSet(),
                look["expression"] as? String ?: return null, look["missing"] as? Boolean ?: return null, visuals)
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
