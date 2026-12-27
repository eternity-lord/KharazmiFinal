package com.example.kharazmiadmin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ClassPeopleFilterTest {
    @Test fun staffCannotFilterByPupilBeforeTeacherResults() {
        val initial = ClassPeopleFilter(true, "  ", "نام قبلی", false)
        assertFalse(initial.showStudent)
        assertNull(initial.student)
        assertFalse(initial.activeOnly)
        val searching = ClassPeopleFilter(true, "  کیان موسوی  ", "نام قبلی", false)
        assertEquals("کیان موسوی", searching.teacher)
        assertFalse(searching.showStudent)
        assertNull(searching.student)
        assertTrue(searching.activeOnly)
    }

    @Test fun aSuccessfulTeacherSearchEnablesThePupilFilter() {
        val filter = ClassPeopleFilter(true, "کیان موسوی", " نگار محمدی ", true)
        assertTrue(filter.showStudent)
        assertEquals("نگار محمدی", filter.student)
        assertTrue(filter.activeOnly)
        assertFalse(ClassPeopleFilter(true, "", "نگار محمدی", true).showStudent)
    }

    @Test fun teachersCanFilterTheirOwnPupilsWithoutSendingATeacherName() {
        val filter = ClassPeopleFilter(false, "معلم دیگر", "نگار", false)
        assertNull(filter.teacher)
        assertTrue(filter.showStudent)
        assertEquals("نگار", filter.student)
        assertTrue(filter.activeOnly)
    }

    @Test fun unknownRoleDoesNotSendSavedFilters() {
        val filter = ClassPeopleFilter(null, "کیان", "نگار", true)
        assertNull(filter.teacher)
        assertNull(filter.student)
        assertFalse(filter.showStudent)
        assertFalse(filter.activeOnly)
    }
}
