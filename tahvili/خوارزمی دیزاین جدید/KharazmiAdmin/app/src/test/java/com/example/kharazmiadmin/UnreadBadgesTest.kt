package com.example.kharazmiadmin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class UnreadBadgesTest {
    private fun chat(unread: Int?) = ConversationItem(1, "Chat", "private", "", "", false, unread_count = unread)

    @Test fun onlyPositiveCountsHaveVisibleLabels() {
        assertNull(unreadBadgeLabel(null))
        assertNull(unreadBadgeLabel(0))
        assertNull(unreadBadgeLabel(-1))
        assertEquals("۷", unreadBadgeLabel(7))
        assertEquals("۱٬۲۳۴", unreadBadgeLabel(1234))
    }

    @Test fun gapCountsMessagesRatherThanConversationsWithoutOverflow() {
        assertEquals(0L, gapUnreadTotal(emptyList()))
        assertEquals(5L, gapUnreadTotal(listOf(chat(2), chat(0), chat(3))))
        assertEquals(Int.MAX_VALUE.toLong() * 2, gapUnreadTotal(listOf(chat(Int.MAX_VALUE), chat(Int.MAX_VALUE))))
        assertNull(gapUnreadTotal(listOf(chat(2), chat(null))))
        assertNull(gapUnreadTotal(listOf(chat(-1))))
    }
}
