package com.obliphur.oit.ui

import com.obliphur.oit.core.ChatMsg
import org.junit.Assert.assertEquals
import org.junit.Test

class ChatUnreadTest {
    private fun message(id: Int, role: String = "ai") = ChatMsg(id, role, "正文", "", uid = "u$id")

    @Test fun countOnlyNewIncomingTail() {
        val old = listOf(message(1), message(2), message(3))
        val current = listOf(message(3), message(4, "me"), message(5))
        val pending = chatUnread(old, current, emptySet())
        assertEquals(listOf(5), pending.toList())
        val expanded = old.take(2) + current + message(6)
        assertEquals(listOf(5, 6), chatUnread(current, expanded, pending).toList())
        assertEquals(pending, chatUnread(current, old.take(2) + current, pending))
        assertEquals(emptySet<Int>(), chatUnread(current, old, pending))
        assertEquals(emptySet<Int>(), chatUnread(emptyList(), old, pending))
    }
}
