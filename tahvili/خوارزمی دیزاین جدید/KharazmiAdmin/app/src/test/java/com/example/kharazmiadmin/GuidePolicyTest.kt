package com.example.kharazmiadmin

import org.junit.Assert.*
import org.junit.Test

class GuidePolicyTest {
    private val admin = GuideAccount(7, "admin", "test-session")
    private val teacher = admin.copy(role = "teacher")

    @Test fun catalogShowsOnlyRelevantTopicsAndSupportsCategoryAndPersianSearch() {
        val adminTopics = GuideCatalog.forRole("admin")
        val teacherTopics = GuideCatalog.forRole("teacher")
        assertTrue(adminTopics.any { it.id == "admin_analytics" })
        assertFalse(teacherTopics.any { it.id.startsWith("admin_") })
        assertEquals(setOf("gap_private"), (adminTopics.map { it.id }.toSet() intersect teacherTopics.map { it.id }.toSet()))
        assertTrue(GuideCatalog.forRole("student").isEmpty())
        assertEquals("کلاس 123 یا", GuideCatalog.normalize("کِلاس ۱۲٣‌ يا!"))
        assertEquals(listOf("teacher_live"), GuideCatalog.filter("teacher", GuideCategory.CLASS, "لايو") { "" }.map { it.id })
        assertTrue(GuideCatalog.filter("teacher", GuideCategory.REPORTS, "لايو") { "" }.isEmpty())
        assertTrue(GuideCatalog.filter("admin", null, "بدون نتیجه ۸۹۰") { "" }.isEmpty())
    }

    @Test fun recipientsUseRoleAndExcludeSelfButNotTeacherIdCollision() {
        val rows = listOf(GapContact(7, "admin", "A"), GapContact(8, "teacher", "B"),
            GapContact(9, "admin", "C"), GapContact(9, "admin", "C"), GapContact(0, "admin", "D"))
        assertEquals(listOf(9), GuideSupport.recipients(admin, rows).map { it.id })
        assertEquals(listOf(7, 9), GuideSupport.recipients(teacher, rows).map { it.id })
        assertTrue(GuideSupport.recipients(admin, rows.take(2)).isEmpty())
        val request = GuideSupport.privateConversation(rows[2])
        assertEquals(ConversationCreateRequest(null, "private", listOf(9), listOf("admin")), request)
    }

    @Test fun draftRequiresOptInAndTransferCannotReplayOrChangeAccountOrChat() {
        assertNull(GuideSupport.draft(false, "سؤال"))
        assertNull(GuideSupport.draft(true, "  \n"))
        assertEquals("سؤال", GuideSupport.draft(true, " سؤال "))
        assertEquals(GuideSupport.MAX_DRAFT, GuideSupport.draft(true, "ی".repeat(2000))!!.length)
        val transfer = GuideDraftTransfer()
        val valid = transfer.prepare(teacher, 13, "سؤال")
        assertNull(transfer.consume("other-key", teacher, 13))
        assertEquals("سؤال", transfer.consume(valid, teacher, 13))
        assertNull(transfer.consume(valid, teacher, 13))
        assertNull(transfer.consume(transfer.prepare(teacher, 13, "سؤال"), teacher, 14))
        assertNull(transfer.consume(transfer.prepare(teacher, 13, "سؤال"), admin, 13))
        assertNull(transfer.consume(transfer.prepare(teacher, 13, "سؤال"), GuideAccount(teacher.id, teacher.role, "new"), 13))
        val discarded = transfer.prepare(teacher, 13, "سؤال")
        transfer.discard(discarded)
        assertNull(transfer.consume(discarded, teacher, 13))
    }
}
