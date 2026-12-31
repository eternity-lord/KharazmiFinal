package com.example.kharazmiadmin

import android.view.LayoutInflater
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.view.isVisible
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TeacherAttendanceSessionStatusDeviceTest {
    @Test fun statusCardFollowsRosterAndNeverInventsAnOfflineNumber() {
        ActivityScenario.launch(TeacherDashboardActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val root = LayoutInflater.from(activity).inflate(R.layout.activity_attendance, null)
                val card = root.findViewById<MaterialCardView>(R.id.cardAttendanceSessionStatus)
                val parent = card.parent as ViewGroup
                assertTrue(parent.indexOfChild(card) > parent.indexOfChild(root.findViewById(R.id.rvAttendanceList)))
                assertFalse(card.isVisible) // Other roles start with no status card.
                val renderer = TeacherAttendanceSessionCard(card)
                val button = card.findViewById<MaterialButton>(R.id.btnAttendanceSessionStatusAction)
                val number = card.findViewById<TextView>(R.id.tvAttendanceSessionStatusNumber)
                val message = card.findViewById<TextView>(R.id.tvAttendanceSessionStatusMessage)
                var retries = 0
                var opened: Int? = null
                val retry = { retries++; Unit }
                val edit: (Int) -> Unit = { opened = it }
                renderer.render(null, retry = retry, edit = edit)
                assertFalse(number.isVisible)
                assertEquals(activity.getString(R.string.att_status_unknown), message.text.toString())
                assertTrue(button.performClick())
                assertEquals(1, retries)
                renderer.render(AttendanceSessionStatus("new", "1405/10/10", true, 8, null), retry = retry, edit = edit)
                assertTrue(number.text.contains("۸"))
                assertFalse(button.isVisible)
                renderer.render(AttendanceSessionStatus("registered", "1405/10/10", true, 8, 5008), retry = retry, edit = edit)
                assertTrue(message.text.contains("امروز"))
                assertTrue(button.isVisible && button.performClick())
                assertEquals(5008, opened)
                renderer.render(AttendanceSessionStatus("edit", "1405/10/09", false, 8, null), retry = retry, edit = edit)
                assertTrue(message.text.contains("۱۴۰۵/۱۰/۰۹"))
                assertFalse(button.isVisible)
            }
        }
    }
}
