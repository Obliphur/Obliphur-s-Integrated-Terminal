package com.obliphur.oit.core

import org.junit.Assert.*
import org.junit.Test

class RoomWorldTest {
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
