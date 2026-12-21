package com.example.kharazmiadmin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ClassBannerNotesTest {
    @Test fun showsDistinctSessionCountOrNoNumericNote() {
        assertEquals(R.string.banner_debt_sessions, ClassBannerNotes.debtNoteRes(2, 4, 1_400_000, 400_000))
        assertNull(ClassBannerNotes.debtNoteRes(null, 4, 1_400_000, 400_000))
        assertNull(ClassBannerNotes.debtNoteRes(0, 4, 0, 0))
        assertNull(ClassBannerNotes.debtNoteRes(0, 1, 100, 50)) // Unlinked legacy charge.
        assertEquals(R.string.banner_debt_contract, ClassBannerNotes.debtNoteRes(0, 0, 0, 100))
    }
}
