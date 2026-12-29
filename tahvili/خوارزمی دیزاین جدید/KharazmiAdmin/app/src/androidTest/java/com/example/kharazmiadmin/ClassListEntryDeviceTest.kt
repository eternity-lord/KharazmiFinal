package com.example.kharazmiadmin

import android.view.View
import android.widget.TextView
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ClassListEntryDeviceTest {
    @Test fun attendanceEntryHasItsOwnTitleAndNeverRedisplaysAddClass() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val entry = ClassManagementActivity.forAttendance(context)
        ActivityScenario.launch<ClassManagementActivity>(entry).use { scenario ->
            fun verify() = scenario.onActivity { activity ->
                assertEquals(activity.getString(R.string.ds_main_menu_class_attendance),
                    activity.findViewById<TextView>(R.id.tvClassManagementTitle).text.toString())
                val addClass = activity.findViewById<View>(R.id.fabAddClass)
                assertEquals(View.GONE, addClass.visibility)
                assertFalse(addClass.hasOnClickListeners())
                activity.findViewById<TextView>(R.id.etClassSearchTeacher).text = "معلم نمونه"
                assertEquals(View.GONE, addClass.visibility)
            }
            verify()
            scenario.recreate()
            verify()
        }
    }

    @Test fun normalClassManagementKeepsItsTitleAndAddClassAction() {
        ActivityScenario.launch(ClassManagementActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                assertEquals(activity.getString(R.string.redesign_classes_title),
                    activity.findViewById<TextView>(R.id.tvClassManagementTitle).text.toString())
                val addClass = activity.findViewById<View>(R.id.fabAddClass)
                assertEquals(View.VISIBLE, addClass.visibility)
                assertTrue(addClass.hasOnClickListeners())
            }
        }
    }
}
