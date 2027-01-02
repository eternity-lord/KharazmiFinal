package com.example.kharazmiadmin

import android.graphics.drawable.LayerDrawable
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
    @Test fun tableUsesDayRowsAndHorizontalTimeBandsWithoutRoundingClassTimes() {
        ActivityScenario.launch(TeacherWeeklyScheduleActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val grid = activity.findViewById<LinearLayout>(R.id.weeklyGrid)
                val labels = activity.findViewById<LinearLayout>(R.id.weeklyDayLabels)
                assertEquals(View.LAYOUT_DIRECTION_RTL, grid.layoutDirection)
                assertEquals(LinearLayout.VERTICAL, grid.orientation)
                val course = WeeklyCourse(7, "ریاضی", "A-7", listOf(0, 6), 1230, 1320, listOf(WeeklyExtraSlot(0, 570, 660)))
                val overlapping = WeeklyCourse(8, "علوم", "B-8", listOf(0), 1200, 1290)
                val outside = WeeklyCourse(9, "کلاس قدیمی", "C-9", listOf(4), 840, 930)
                var clicked: Pair<Int, WeeklyCourse>? = null
                var empty: Pair<Int, Int>? = null
                val hidden = TeacherWeeklyGrid(activity).render(grid, labels, listOf(course, overlapping, outside),
                    select = { day, selected -> clicked = day to selected }, selectEmpty = { day, start -> empty = day to start })
                assertEquals(listOf(outside), hidden)
                assertEquals(8, grid.childCount)
                val saturday = grid.getChildAt(1) as FrameLayout
                val friday = grid.getChildAt(7) as FrameLayout
                assertEquals(8, labels.childCount)
                assertEquals("روز", (labels.getChildAt(0) as TextView).text)
                assertEquals("شنبه", (labels.getChildAt(1) as TextView).text)
                assertEquals("جمعه", (labels.getChildAt(7) as TextView).text)
                assertEquals(saturday.layoutParams.height, labels.getChildAt(1).layoutParams.height)
                val header = grid.getChildAt(0) as FrameLayout
                val dayHeader = labels.getChildAt(0)
                val dayDivider = dayHeader.background as LayerDrawable
                val timeDivider = header.getChildAt(0).background as LayerDrawable
                for (divider in listOf(dayDivider, timeDivider)) {
                    assertEquals(1, divider.getLayerWidth(1))
                    assertEquals(1, divider.getLayerHeight(2))
                }
                val scale = activity.resources.configuration.fontScale.coerceAtLeast(1f)
                val density = activity.resources.displayMetrics.density
                assertTrue(dayHeader.layoutParams.width + 3 * header.getChildAt(0).layoutParams.width <= 360 * density * scale)
                assertTrue(friday.layoutParams.height <= 54 * density * scale)
                assertEquals(listOf(
                    "۰۸:۰۰ تا ۰۹:۳۰", "۰۹:۳۰ تا ۱۱:۰۰", "۱۱:۰۰ تا ۱۲:۳۰", "۱۲:۳۰ تا ۱۴:۰۰",
                    "۱۴:۰۰ تا ۱۵:۰۰\nاستراحت", "۱۵:۰۰ تا ۱۶:۳۰", "۱۶:۳۰ تا ۱۸:۰۰",
                    "۱۸:۰۰ تا ۱۹:۳۰", "۱۹:۳۰ تا ۲۱:۰۰", "۲۱:۰۰ تا ۲۲:۳۰"
                ), header.children.filterIsInstance<TextView>().map { it.text.toString() }.toList())
                val saturdayCopies = saturday.children.filterIsInstance<TextView>().filter { it.text == "ریاضی" }.toList()
                assertEquals(2, saturdayCopies.size)
                assertTrue(saturdayCopies.any { it.contentDescription.contains("۰۹:۳۰") })
                val first = saturdayCopies.single { it.contentDescription.contains("۲۰:۳۰") }
                val second = friday.children.filterIsInstance<TextView>().single { it.text == "ریاضی" }
                assertEquals("ریاضی", first.text.toString())
                assertTrue(first.contentDescription.contains("۲۰:۳۰") && first.contentDescription.contains("۲۲:۰۰"))
                val firstPosition = first.layoutParams as FrameLayout.LayoutParams
                val secondPosition = second.layoutParams as FrameLayout.LayoutParams
                assertEquals(secondPosition.marginStart, firstPosition.marginStart)
                assertTrue(firstPosition.topMargin > secondPosition.topMargin)
                assertTrue(second.performClick())
                assertEquals(6 to course, clicked)
                val emptyCell = saturday.getChildAt(0) as TextView
                assertEquals(activity.getString(R.string.weekly_empty_slot_hint), emptyCell.text)
                assertTrue(emptyCell.performClick())
                assertEquals(0 to 480, empty)
                assertFalse(saturday.getChildAt(4).isClickable) // Rest band.
                assertFalse(friday.getChildAt(8).isClickable) // Occupied in part by the class.
                assertFalse(friday.getChildAt(9).isClickable) // The earlier 20:30 class overlaps it.
                val sunday = grid.getChildAt(2) as FrameLayout
                assertTrue(sunday.getChildAt(9).performClick())
                assertEquals(1 to 1260, empty)
            }
        }
    }
}
