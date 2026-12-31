package com.example.kharazmiadmin

import android.view.View
import android.widget.TextView
import androidx.core.graphics.ColorUtils
import androidx.core.view.ViewCompat
import androidx.test.core.app.ActivityScenario
import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.click
import androidx.test.espresso.assertion.ViewAssertions.doesNotExist
import androidx.test.espresso.matcher.RootMatchers.isDialog
import androidx.test.espresso.matcher.ViewMatchers.withId
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.google.android.material.button.MaterialButton
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TeacherAttendanceActionsDeviceTest {
    @Test fun dialogHasABoldHeadingAndTwoReadableOutlinedRtlActions() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            open(scenario)
            onView(withId(R.id.tvTeacherAttendanceActionsTitle)).inRoot(isDialog()).check { view, missing ->
                if (missing != null) throw missing
                val heading = view as TextView
                assertTrue(ViewCompat.isAccessibilityHeading(heading))
                assertEquals(heading.context.getString(R.string.tdash_att_title), heading.text.toString())
                assertBold(heading, R.dimen.font_size_page_title)
            }
            val actions = listOf(R.id.btnTeacherAttendanceNew to R.string.tdash_att_action_new,
                R.id.btnTeacherAttendanceEdit to R.string.tdash_att_action_edit)
            for ((id, label) in actions) {
                onView(withId(id)).inRoot(isDialog()).check { view, missing ->
                    if (missing != null) throw missing
                    val button = view as MaterialButton
                    assertEquals(View.LAYOUT_DIRECTION_RTL, button.layoutDirection)
                    assertEquals(button.context.getString(label), button.text.toString())
                    assertTrue(button.height >= button.resources.getDimensionPixelSize(R.dimen.min_touch_target))
                    assertTrue(button.strokeWidth > 0)
                    assertEquals(UiColors.resolve(button.context, R.color.ds_accent), button.strokeColor!!.defaultColor)
                    assertBold(button, R.dimen.font_size_section_title)
                }
            }
        }
    }

    @Test fun eachActionDismissesTheDialogAndKeepsItsExistingDestination() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            val instrumentation = InstrumentationRegistry.getInstrumentation()
            val destinations = listOf(R.id.btnTeacherAttendanceNew to AttendanceClassPickerActivity::class.java,
                R.id.btnTeacherAttendanceEdit to PastSessionsActivity::class.java)
            for ((id, target) in destinations) {
                val monitor = instrumentation.addMonitor(target.name, null, true)
                try {
                    open(scenario)
                    onView(withId(id)).inRoot(isDialog()).perform(click())
                    assertEquals(1, monitor.hits)
                    onView(withId(id)).check(doesNotExist())
                } finally {
                    instrumentation.removeMonitor(monitor)
                }
            }
        }
    }

    private fun open(scenario: ActivityScenario<TeacherDashboardActivity>) {
        scenario.onActivity { assertTrue(it.findViewById<View>(R.id.cardAttendance).performClick()) }
    }

    private fun assertBold(view: TextView, size: Int) {
        assertTrue(view.typeface.isBold || view.paint.isFakeBoldText)
        assertTrue(view.textSize >= view.resources.getDimension(size) - 1f)
        val surface = UiColors.resolve(view.context, R.color.ds_bg_surface)
        assertTrue(ColorUtils.calculateContrast(view.currentTextColor, surface) >= 4.5)
        assertTrue((0 until view.lineCount).all { view.layout.getEllipsisCount(it) == 0 })
    }
}
