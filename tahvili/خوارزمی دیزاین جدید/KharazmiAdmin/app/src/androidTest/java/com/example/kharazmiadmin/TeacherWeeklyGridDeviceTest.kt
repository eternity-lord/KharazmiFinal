package com.example.kharazmiadmin

import android.view.View
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.view.children
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TeacherWeeklyGridDeviceTest {
    @Test fun tableUsesRtlAndShowsTheSameClassInBothSelectedDays() {
        ActivityScenario.launch(TeacherWeeklyScheduleActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val grid = activity.findViewById<LinearLayout>(R.id.weeklyGrid)
                assertEquals(View.LAYOUT_DIRECTION_RTL, grid.layoutDirection)
                val course = WeeklyCourse(7, "ریاضی", "A-7", listOf(0, 6), 1230, 1320)
                val overlapping = WeeklyCourse(8, "علوم", "B-8", listOf(0), 1200, 1290)
                val outside = WeeklyCourse(9, "کلاس قدیمی", "C-9", listOf(4), 840, 930)
                var clicked: WeeklyCourse? = null
                val hidden = TeacherWeeklyGrid(activity).render(grid, listOf(course, overlapping, outside)) { clicked = it }
                assertEquals(listOf(outside), hidden)
                assertEquals(8, grid.childCount)
                val saturday = grid.getChildAt(1) as FrameLayout
                val friday = grid.getChildAt(7) as FrameLayout
                assertEquals("شنبه", (saturday.getChildAt(0) as TextView).text)
                assertEquals("جمعه", (friday.getChildAt(0) as TextView).text)
                val first = saturday.children.filterIsInstance<TextView>().single { it.text.contains("A-7") }
                val second = friday.children.filterIsInstance<TextView>().single { it.text.contains("A-7") }
                assertTrue(first.text.contains("ریاضی"))
                assertTrue(first.text.contains("۲۰:۳۰") && first.text.contains("۲۲:۰۰"))
                assertTrue((first.layoutParams as FrameLayout.LayoutParams).marginStart >
                    (second.layoutParams as FrameLayout.LayoutParams).marginStart)
                assertTrue(second.performClick())
                assertEquals(course, clicked)
            }
        }
    }
}
