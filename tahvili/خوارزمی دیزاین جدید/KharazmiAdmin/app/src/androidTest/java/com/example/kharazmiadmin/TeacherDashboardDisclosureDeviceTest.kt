package com.example.kharazmiadmin

import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.TextView
import androidx.test.core.app.ActivityScenario
import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.assertion.ViewAssertions.matches
import androidx.test.espresso.matcher.RootMatchers.isDialog
import androidx.test.espresso.matcher.ViewMatchers.isDisplayed
import androidx.test.espresso.matcher.ViewMatchers.withText
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TeacherDashboardDisclosureDeviceTest {
    @Test fun schoolTitleAndLiveDateStayAboveTheExistingTeacherActions() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val school = activity.findViewById<TextView>(R.id.tvTeacherHeaderInstitute)
                val date = activity.findViewById<TextView>(R.id.tvTeacherHeaderShamsiDate)
                val clock = activity.findViewById<TextView>(R.id.tvTeacherHeaderClock)
                val options = activity.findViewById<View>(R.id.tvTitle)
                val header = school.parent as ViewGroup
                assertTrue(header.indexOfChild(school) < header.indexOfChild(date.parent as View))
                assertTrue(header.indexOfChild(date.parent as View) < header.indexOfChild(options.parent as View))
                assertTrue(school.text.isNotBlank())
                assertTrue(date.text.isNotBlank())
                assertTrue(clock.text.toString().matches(Regex("[0-9]{2}:[0-9]{2}")))
                assertTrue(activity.findViewById<View>(R.id.btnTeacherInstituteContact).isShown)
                assertTrue(activity.findViewById<View>(R.id.cardTeacherEvents).isShown)
                assertFalse(activity.findViewById<View>(R.id.teacherEventsDetails).isShown)
            }
        }
    }

    @Test fun classSurnameSearchSitsAboveListAndSurvivesRecreation() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val field = activity.findViewById<View>(R.id.teacherClassSurnameField)
                val list = activity.findViewById<View>(R.id.rvMyClasses)
                val parent = list.parent as ViewGroup
                assertTrue(parent.indexOfChild(field) in 0 until parent.indexOfChild(list))
                activity.findViewById<EditText>(R.id.teacherClassSurname).setText("کریمی")
            }
            scenario.recreate()
            scenario.onActivity { activity ->
                assertEquals("کریمی", activity.findViewById<EditText>(R.id.teacherClassSurname).text.toString())
            }
        }
    }

    @Test fun eventsStartCollapsedAndExpandIndependentlyOfToday() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val card = activity.findViewById<View>(R.id.cardTeacherEvents)
                val toggle = activity.findViewById<View>(R.id.btnTeacherEventsToggle)
                val details = activity.findViewById<View>(R.id.teacherEventsDetails)
                assertTrue(card.isShown)
                assertFalse(details.isShown)
                assertTrue(toggle.performClick())
                assertTrue(details.isShown)
                assertFalse(activity.findViewById<View>(R.id.teacherTodayDetails).isShown)
            }
            scenario.recreate()
            scenario.onActivity { activity ->
                val details = activity.findViewById<View>(R.id.teacherEventsDetails)
                assertTrue(details.isShown)
                assertTrue(activity.findViewById<View>(R.id.btnTeacherEventsToggle).performClick())
                assertFalse(details.isShown)
            }
        }
    }

    @Test fun todayStartsCollapsedAndContactOpensOutsideIt() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val toggle = activity.findViewById<View>(R.id.btnTeacherTodayToggle)
                val details = activity.findViewById<View>(R.id.teacherTodayDetails)
                val shortcuts = activity.findViewById<View>(R.id.btnTeacherGap)
                val contact = activity.findViewById<View>(R.id.btnTeacherInstituteContact)
                assertFalse(details.isShown)
                assertTrue(contact.isShown)
                assertTrue(toggle.performClick())
                assertTrue(shortcuts.isShown)
            }
            scenario.recreate()
            scenario.onActivity { activity ->
                assertTrue(activity.findViewById<View>(R.id.teacherTodayDetails).isShown)
                activity.findViewById<View>(R.id.btnTeacherTodayToggle).performClick()
                assertFalse(activity.findViewById<View>(R.id.teacherTodayDetails).isShown)
                assertTrue(activity.findViewById<View>(R.id.btnTeacherInstituteContact).performClick())
            }
            onView(withText(R.string.tdash_institute_contact)).inRoot(isDialog()).check(matches(isDisplayed()))
        }
    }
}
