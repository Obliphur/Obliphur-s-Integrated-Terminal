package com.obliphur.oit.core

import org.junit.Assert.*
import org.junit.Test

class RoomWorldTest {
    private val coat = mapOf("v" to 1, "id" to "user_coat", "part" to "body", "slot" to "outer_style",
        "color" to "#354C65", "template" to "long_coat", "trim_color" to "#BB8921", "material" to "wool",
        "pattern" to "double_breasted", "length" to .85, "closure" to "open", "partial" to true)

    private fun readVisuals(raw: Any): RoomWorld.Pose {
        val look = mapOf("model" to "user", "layers" to listOf("shirt"), "expression" to "focus",
            "missing" to true, "visuals" to raw)
        val pose = mapOf("anchor" to listOf(.3, .4, 0), "facing" to listOf(0, 1), "posture" to "stand",
            "activity" to "阅读", "location" to mapOf("kind" to "floor"), "appearance" to look)
        val world = mapOf("version" to 1, "room_id" to "home", "room_m" to 5.2, "revision" to "abc",
            "issues" to emptyList<String>(), "actors" to mapOf("user" to pose), "furniture" to emptyMap<String, Any>())
        return RoomWorld.read(world, "home")!!.actors.getValue("user")
    }

    @Test fun visualSnapshotKeepsLayerOrderAndCopiesPanels() {
        val points = mutableListOf<Any>("#354c65", 0, 0, 20, 0, 10, 16)
        val rawDesign = mapOf("name" to "冬衣", "slot" to "outer_style", "color" to "#354c65",
            "length" to 19, "waist" to 10, "hem" to 12, "opening" to 3,
            "front" to listOf(points), "back" to listOf(points))
        val top = mapOf("v" to 1.0, "id" to "shirt", "part" to "body", "slot" to "top_style",
            "color" to "#fffafa", "fallback" to true, "design" to (rawDesign - "slot" - "opening"))
        val pose = readVisuals(listOf(top, coat + ("design" to rawDesign)))
        val visuals = pose.appearance!!.visuals
        points.clear()
        assertEquals(listOf("shirt", "user_coat"), visuals.map { it.id })
        assertTrue(visuals[0].fallback)
        assertNotNull(visuals[0].design)
        with(visuals[1]) {
            assertEquals("#354c65", color)
            assertEquals("#bb8921", trimColor)
            assertEquals("long_coat", template)
            assertEquals("wool", material)
            assertEquals("double_breasted", pattern)
            assertEquals(.85, length!!, .001)
            assertEquals("open", closure)
            assertTrue(partial)
            assertFalse(fallback)
            assertEquals(3, design!!.measures["opening"])
            assertEquals(listOf(0, 0, 20, 0, 10, 16), design.front.single().coordinates)
            assertEquals(design.front, design.back)
        }
        assertEquals(visuals, RoomWorld.Camera(2).view(pose).appearance!!.visuals)
    }

    @Test fun brokenVisualsDoNotInvalidatePoseOrLegacyAppearance() {
        val legacy = RoomWorld.Appearance("user", setOf("shirt"), "focus", true)
        assertEquals(legacy, readVisuals("wrong").appearance)
        val broken = listOf(null, 3, coat - "v", coat + ("v" to 2), coat + ("slot" to "other"),
            coat + ("id" to "x".repeat(65)), coat + ("part" to "none"), coat + ("color" to "url(test)"))
        assertEquals(legacy, readVisuals(broken).appearance)
        val degraded = coat + mapOf("length" to Double.NaN, "material" to "url(test)", "partial" to "true",
            "design" to mapOf("slot" to "outer_style", "name" to "大衣", "color" to "#000000",
                "front" to listOf(listOf("#000000", 0, 0, 20, 17, 2, 2)),
                "back" to listOf(listOf("#000000", 0, 0, 20, 16, 2, 2))))
        val look = readVisuals(broken + listOf(degraded, coat)).appearance!!
        assertEquals(legacy, look.copy(visuals = emptyList()))
        with(look.visuals.single()) {
            assertNull(length)
            assertNull(design)
            assertNull(material)
            assertFalse(partial)
        }
    }

    @Test fun readAndFallBack() {
        val pose = mapOf("contacts" to mapOf("points" to mapOf("left_palm" to listOf(.2,.3,.8)),
            "working" to listOf("left")), "anchor" to listOf(.3, .4, .495), "facing" to listOf(0, 1),
            "posture" to "sit", "activity" to "阅读", "location" to mapOf(
                "kind" to "support", "furniture_id" to "chair", "slot_id" to "s"))
        val scene = mapOf("version" to 1, "room_id" to "home", "room_m" to 5.2,
            "revision" to "abc", "issues" to emptyList<String>(), "actors" to mapOf("user" to pose),
            "furniture" to mapOf("chair" to mapOf("slots" to mapOf("s" to mapOf("type" to "seat")))))
        assertEquals("chair", RoomWorld.read(scene, "home")?.actors?.get("user")?.furnitureId)
        val seat = RoomWorld.read(scene, "home")!!.actors.getValue("user")
        for (q in 0..3) {
            val camera = RoomWorld.Camera(q)
            val poseView = camera.view(seat)
            val (x, y) = poseView.anchor
            val point = camera.floorPoint(410 + (x-y)*320, 164 + (x+y)*168)!!
            assertEquals(.3, point[0], 1e-8)
            assertEquals(.4, point[1], 1e-8)
            assertEquals(.8, poseView.contacts.getValue("left_palm")[2], 1e-8)
            assertNull(camera.floorPoint(-100.0, -100.0))
        }
        assertEquals(listOf(-1.0, 0.0), RoomWorld.Camera(1).view(seat).facing)
        assertEquals(listOf(.3,.4,.495), seat.anchor)
        assertNull(seat.appearance)
        val look = mapOf("model" to "gemina", "layers" to listOf("headphones", "bag"),
            "expression" to "focus", "missing" to false)
        fun dressed(id: String) = RoomWorld.read(scene + ("actors" to mapOf(id to
            (pose + ("appearance" to look)))), "home")!!.actors.getValue(id).appearance
        assertEquals(setOf("bag", "headphones"), dressed("Gemina.txt")?.layers)
        assertTrue(dressed("Gemina.txt")!!.visuals.isEmpty())
        assertNull(dressed("Charlotte.txt"))
        assertEquals(setOf("left"), seat.workingHands)
        assertEquals(.8, seat.contacts.getValue("left_palm").last(), .001)
        assertNull(RoomWorld.read(null, "home"))
        assertNull(RoomWorld.read(scene, "lounge"))
        assertNull(RoomWorld.read(scene + ("version" to 2), "home"))
        assertNull(RoomWorld.read(scene - "furniture", "home"))
        assertNull(RoomWorld.read(scene + ("issues" to listOf("invalid")), "home"))
        val floor = pose + mapOf("anchor" to listOf(.5, .5, 0), "posture" to "stand",
            "location" to mapOf("kind" to "floor", "x" to .5, "y" to .5))
        val linked = scene + mapOf("actors" to mapOf("user" to floor,"npc" to floor),
            "companions" to mapOf("npc" to listOf(.1, 0)), "party_blocked" to true)
        assertTrue(RoomWorld.read(linked, "home")!!.partyBlocked)
        assertNull(RoomWorld.read(linked + ("actors" to mapOf("user" to floor)), "home"))
        assertEquals("stand", RoomWorld.read(scene + ("actors" to mapOf("user" to floor)),
            "home")?.actors?.get("user")?.posture)
    }
}
