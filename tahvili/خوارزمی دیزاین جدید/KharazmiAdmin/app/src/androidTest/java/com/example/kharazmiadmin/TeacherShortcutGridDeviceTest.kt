package com.example.kharazmiadmin

import android.content.Context
import android.view.Gravity
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import androidx.test.core.app.ActivityScenario
import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.assertion.ViewAssertions.matches
import androidx.test.espresso.matcher.RootMatchers.isDialog
import androidx.test.espresso.matcher.ViewMatchers.isDisplayed
import androidx.test.espresso.matcher.ViewMatchers.withText
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.google.android.material.card.MaterialCardView
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TeacherShortcutGridDeviceTest {
    @Test fun attendanceIsFirstAndAloneAndRelatedShortcutsHaveGoldFrames() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val grid = activity.findViewById<LinearLayout>(R.id.teacherShortcutGrid)
                assertEquals(View.LAYOUT_DIRECTION_RTL, grid.layoutDirection)
                val attendance = grid.getChildAt(0) as MaterialCardView
                assertEquals(R.id.cardAttendance, attendance.id)
                assertEquals(LinearLayout.LayoutParams.MATCH_PARENT, attendance.layoutParams.width)

                val pairs = listOf(
                    R.id.cardRegisterStudent to R.id.cardTeacherStudentDirectory,
                    R.id.cardRegisterClass to R.id.cardTeacherClasses,
                    R.id.cardFastInvoice to R.id.cardTeacherRemittances,
                    R.id.cardReports to R.id.cardInstituteTariff,
                    R.id.cardIncompleteClasses to R.id.cardPendingApproval,
                    R.id.cardTeacherShareDebtors to R.id.cardInstituteShareDebtors,
                )
                val expectedGold = UiColors.resolve(activity, R.color.ds_accent)
                fun checkGold(card: MaterialCardView) {
                    assertEquals(expectedGold, card.strokeColorStateList?.defaultColor)
                    assertTrue(card.strokeWidth > 0)
                }
                checkGold(attendance)
                pairs.forEachIndexed { index, pair ->
                    val row = grid.getChildAt(index + 1) as LinearLayout
                    assertEquals(LinearLayout.HORIZONTAL, row.orientation)
                    assertEquals(2, row.childCount)
                    assertEquals(pair.first, row.getChildAt(0).id)
                    assertEquals(pair.second, row.getChildAt(1).id)
                    for (i in 0..1) {
                        val card = row.getChildAt(i) as MaterialCardView
                        assertEquals(1f, (card.layoutParams as LinearLayout.LayoutParams).weight, 0f)
                        checkGold(card)
                    }
                }
                val name = activity.findViewById<TextView>(R.id.tvTeacherHeaderInstitute)
                val date = activity.findViewById<TextView>(R.id.tvTeacherHeaderShamsiDate)
                val clock = activity.findViewById<TextView>(R.id.tvTeacherHeaderClock)
                assertEquals(Gravity.CENTER, name.gravity)
                assertEquals(expectedGold, date.currentTextColor)
                assertTrue(date.typeface.isBold || date.paint.isFakeBoldText)
                assertTrue(clock.typeface.isBold || clock.paint.isFakeBoldText)
            }
        }
    }

    @Test fun editRemittanceOpensItsOwnPickerAndKeepsDeletionASeparateAction() {
        val prefs = InstrumentationRegistry.getInstrumentation().targetContext
            .getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val oldRole = prefs.getString("USER_ROLE", null)
        prefs.edit().putString("USER_ROLE", "teacher").commit()
        try {
            ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
                scenario.onActivity { activity ->
                    val edit = activity.findViewById<View>(R.id.cardTeacherRemittances)
                    assertEquals(View.VISIBLE, edit.visibility)
                    assertTrue(edit.performClick())
                }
                onView(withText(R.string.tdash_remittance_edit)).inRoot(isDialog()).check(matches(isDisplayed()))
                onView(withText(R.string.tdash_remittance_delete)).inRoot(isDialog()).check(matches(isDisplayed()))
            }
        } finally {
            prefs.edit().putString("USER_ROLE", oldRole).commit()
        }
    }
}
